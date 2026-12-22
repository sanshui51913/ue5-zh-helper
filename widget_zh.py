"""Offline UMG localization. Only the editor's display table and live row renderers are used."""
from collections import Counter
import hashlib
import json
import re
import struct
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ZH = ("zh", "zh-CN", "zh-Hans", "zh-Hans-CN", "zh-SG", "zh-Hans-SG")
_KEY = re.compile(rb"\[([0-9A-F]{32})\]\0\x21\0\0\0([0-9A-F]{32})\0")
_WORDS = re.compile(r"[A-Za-z]+|[0-9]+|[^\w\s]|_",re.ASCII)
_SKIP = re.compile(r"[/\\]{2}|[\\<>%$@]|\w/\w|\w\.\w|[{}]|^[-+.]?\d+([.]\d+)?$")
_handle = None
_next = 0
_pending = None
_scanned = set()
_recheck = 0
_own = {}
_ambiguous = set()
_warned = set()
_long_text = {}
_terms = {}
_skip = set()
_is_zh = True
_special = {}
_panel_stamps = {}
_next_probe = 0.0
_waiting = {}
_TABS = {
    "ReadMe": ("ReadMe", "Read Me"),
    "Controls": ("Controls",),
    "GameAnimationWidget": ("GameAnimationWidget", "Game Animation Widget"),
    "EUW_MetaSoundPresetCreator_Foley": ("EUW Meta Sound Preset Creator Foley", "EUW MetaSound Preset Creator Foley"),
}
_FOLEY = ("Meta Sound Template", "MetaSound Template", "Active Selection", "Waves", "Waves Input Name")



def _norm(text):
    return text.replace('\r\n','\n').strip().casefold()


def load_terms():
    from ue5_zh_helper import load_glossary
    global _terms, _skip, _long_text
    user = json.loads((HERE/'ui_zh.json').read_text(encoding='utf-8-sig'))
    sample = json.loads((HERE/'game_animation_zh.json').read_text(encoding='utf-8-sig'))
    terms = {}
    for group in [load_glossary(force_reload=True)['terms_lower'],sample['labels'],
                  sample['options'],user['terms'],user['overrides']]:
        for k,v in group.items():
            if not isinstance(v,str) or not v.strip():
                continue
            if sorted(re.findall(r'{[^{}]*}',k)) != sorted(re.findall(r'{[^{}]*}',v)):
                continue
            code = re.search(r' (\(\d+\))$',k)
            if code and code[1] not in v:
                v += ' '+code[1]
            terms[_norm(k)] = v
    _terms = terms
    _long_text = user.get("long_text", {})
    _skip = {_norm(x) for x in user['skip']}


def translate(value):
    if not value or not value.isascii():
        return value
    original = value.strip()
    core = original.rstrip(':').strip()
    if not core or _norm(original) in _skip or _norm(core) in _skip:
        return value
    zh = _terms.get(_norm(original))
    if not zh and len(original)>40:
        zh = _long_text.get(hashlib.sha256(_norm(original).encode("utf8")).hexdigest())
    if not zh:
        suffix = '：' if original.endswith(':') else ''
        num = re.search(r'\s*(\(\d+\))$',core)
        if num:
            suffix = ' '+num[1]+suffix
            core = core[:num.start()].strip()
        zh = _terms.get(_norm(core))
        if not zh:
            if len(core)>80 or _SKIP.search(core) or not re.fullmatch(r'[\w /&+-]+',core):
                return value
            parts = _WORDS.findall(re.sub(r'(?<=[a-z])(?=[A-Z])',' ',core.replace('_',' ')))
            out = []
            while parts:
                if parts[0] in ('/', '&', '+', '-') or parts[0].isdigit():
                    out.append(parts.pop(0))
                    continue
                for size in range(min(5,len(parts)),0,-1):
                    chunk = ' '.join(parts[:size]).lower()
                    if chunk in _terms and chunk not in _skip:
                        out.append(_terms[chunk])
                        del parts[:size]
                        break
                else:
                    return value
            zh = ''.join(out)
            if not re.search('[一-龥]',zh):
                return value
        zh += suffix
    return value[:len(value)-len(value.lstrip())]+zh+value[len(value.rstrip()):]


def records(data):
    """Read UE stable-key FText records only. Verify serialized lengths and namespace."""
    # Legacy editor category text with no package namespace. Match only this exact label.
    for m in re.finditer(rb"\0\0\0\0\x21\0\0\0([A-F0-9]{32})\0\x11\0\0\0Active Selection\0", data):
        yield ("", m[1].decode("ascii")), "Active Selection"
    for m in _KEY.finditer(data):
        # The namespace is either [package] or 'namespace [package]'.
        end = m.start()
        # Avoid a wildcard scan over large binary packages.
        start = end
        while start>0 and end-start<=100 and 32<=data[start-1]<127:
            start-=1
        if start<4 or end-start>100 or struct.unpack_from('<i',data,start-4)[0]!=end-start+35:
            continue
        namespace=data[start:end].decode('ascii')
        if namespace and not namespace.endswith(' '):
            continue
        if m.end()+4>len(data):
            continue
        n = struct.unpack_from('<i',data,m.end())[0]
        if not 1<n<=8192:
            continue
        raw = data[m.end()+4:m.end()+4+n]
        if len(raw)==n and raw.endswith(b'\0') and b'\0' not in raw[:-1] and raw.isascii():
            yield (namespace.rstrip(),m[2].decode('ascii')),raw[:-1].decode('ascii')


def _publish(u,identity,source,target):
    p = u.PolyglotTextData()
    p.set_editor_properties(dict(category=u.LocalizedTextSourceCategory.EDITOR,
        native_culture='en',namespace=identity[0],key=identity[1],native_string=source,
        localized_strings={c:target for c in ZH if c!='zh'},is_minimal_patch=True))
    return str(u.TextLibrary.polyglot_data_to_text(p))==target


def _load_widget(u,path):
    if not path.is_file() or path.stat().st_size>32*1024*1024:
        return 0
    count=0
    for identity,source in set(records(path.read_bytes())):
        if identity in _ambiguous:
            continue
        if identity in _own:
            if _own[identity][0]!=source:
                old=_own.pop(identity)[0]
                _publish(u,identity,old,old)
                _ambiguous.add(identity)
            elif _own[identity][1]!=translate(source):
                updated=translate(source)
                if _publish(u,identity,source,updated):
                    _own[identity]=(source,updated)
            continue
        target=translate(source)
        if target==source:
            continue
        existing=u.TextLibrary.find_text_in_live_table_advanced(*identity,source)
        if existing is not None and str(existing) not in ('',source):
            continue
        if _publish(u,identity,source,target):
            _own[identity]=(source,target)
            count+=1
    return count


def _paths(u):
    registry=u.AssetRegistryHelpers.get_asset_registry()
    if registry.is_loading_assets():
        return None
    root=Path(u.Paths.convert_relative_path_to_full(u.Paths.project_content_dir()))
    result=set()
    for mod,cls in [('UMGEditor','WidgetBlueprint'),('Blutility','EditorUtilityWidgetBlueprint')]:
        for asset in registry.get_assets_by_class(u.TopLevelAssetPath('/Script/'+mod,cls),True):
            package=str(asset.package_name)
            if package.startswith('/Game/') and '..' not in package:
                result.add(root/(package[6:]+'.uasset'))
                base = package.rsplit('/',1)[-1]
                if base in _TABS or base == 'EUW_SimpleConsoleDropdown':
                    _special[package+'.'+base] = base
    return sorted(result,reverse=True)


def _caption(source, duplicates):
    target = translate(source) if _is_zh else source
    if target != source and target in duplicates:
        return target+' ('+source+')'
    return target


def _sync_caption(u, box, duplicates):
    # Only called for default combos for which this module installed the row renderer.
    display = getattr(u, 'ZhWidgetDisplayLibrary', None)
    if display is None:
        return
    source = box.get_selected_option()
    target = _caption(source, duplicates)
    if not source or source == target:
        return
    if box.is_open():
        _waiting[box.get_path_name()] = (str(box), source, duplicates)
    else:
        display.translate_selection(box, source, target)


def _opened(u):
    """Probe only the small set of known tabs, not every UObject on every frame."""
    subsystem = u.get_editor_subsystem(u.EditorUtilitySubsystem)
    changed = False
    for path in _special:
        bp = u.find_object(None, path)
        widget = (subsystem.find_utility_widget_from_blueprint(bp)
                  if isinstance(bp, u.EditorUtilityWidgetBlueprint) else None)
        stamp = str(widget) if widget else None
        if _panel_stamps.get(path) != stamp:
            _panel_stamps[path] = stamp
            changed = True
    return changed


def _tabs(u):
    display = getattr(u, 'ZhWidgetDisplayLibrary', None)
    if display is None:
        return
    subsystem = u.get_editor_subsystem(u.EditorUtilitySubsystem)
    for path, name in _special.items():
        if name not in _TABS:
            continue
        bp = u.find_object(None, path)
        if not isinstance(bp, u.EditorUtilityWidgetBlueprint):
            continue
        widget = subsystem.find_utility_widget_from_blueprint(bp)
        if not widget:
            continue
        tab_id = subsystem.get_tab_id_from_blueprint(bp)
        for caption in _TABS[name]:
            translated = translate(caption)
            if translated != caption and display.translate_tab(tab_id, caption, translated) == translated:
                break
        if name == "EUW_MetaSoundPresetCreator_Foley":
            display.translate_foley(widget, {label:translate(label) for label in _FOLEY})


def _row_factory(u,font,duplicates):
    def generate(source):
        try:
            target=_caption(source, duplicates)
            if source==target:
                return None  # UComboBoxString falls back to its native renderer.
            row=u.TextBlock()
            row.set_text(u.Text(target))
            row.set_font(font)
            row.set_tool_tip_text(u.Text(source))
            return row
        except Exception as error:
            _warn(u,'row',error)
            return None
    return generate


def _attach(u,box):
    event=box.get_editor_property('on_generate_widget_event')
    if event.is_bound():
        return False
    values=[box.get_option_at_index(i) for i in range(box.get_option_count())]
    pairs={v:translate(v) for v in values}
    lines=[v+'  →  '+target for v,target in pairs.items() if v!=target]
    if not lines:
        return False
    # Keep no UObject references to worlds, windows, or the combo box itself.
    duplicates={t for t,n in Counter(pairs.values()).items() if n>1}
    event.bind_callable(_row_factory(u,box.font.copy(),duplicates))
    box.refresh_options()
    _sync_caption(u,box,duplicates)
    if len(lines)<=24 and not box.tool_tip_widget and not str(box.tool_tip_text):
        box.set_tool_tip_text(u.Text('\n'.join(lines)))
    return True


def _boxes(u):
    count=0
    pending = dict(_waiting)
    _waiting.clear()
    for b in u.ObjectIterator(u.ComboBoxString):
        path=b.get_path_name()
        if '.WidgetTree_' not in path or 'Default__' in path or 'REINST_' in path:
            continue
        if 'PreviewWorld' in path or '/Temp/Untitled' in path and 'Preview' in path:
            continue
        owner=b.get_outer()
        for _ in range(12):
            if not owner or isinstance(owner,u.UserWidget):
                break
            owner=owner.get_outer()
        if not owner or not isinstance(owner,u.UserWidget):
            continue
        if not owner.get_class().get_path_name().startswith('/Game/'):
            continue
        while owner and not isinstance(owner,u.EditorUtilityWidget) and not owner.is_in_viewport():
            owner=owner.get_outer()
            while owner and not isinstance(owner,u.UserWidget):
                owner=owner.get_outer()
        if not owner:
            continue
        try:
            saved = pending.get(path)
            if saved and saved[0] == str(b) and saved[1] == b.get_selected_option():
                _sync_caption(u,b,saved[2])
            if _attach(u,b):
                count+=1
        except Exception as e:
            _warn(u,'跳过下拉框 '+b.get_name(),e)
    return count


def _warn(u,kind,error):
    if kind not in _warned:
        _warned.add(kind)
        u.log_warning('[UE5中文助手] '+kind+' '+str(error))


def _tick(delta):
    global _next,_pending,_is_zh,_recheck,_next_probe
    now=time.monotonic()
    if now<_next and (now<_next_probe or not _is_zh or not _special):
        return
    import unreal as u
    if now<_next:
        _next_probe=now+0.08
        try:
            if not _opened(u):
                return
        except Exception as e:
            _warn(u,'面板检测失败',e)
            return
    _next=now+1.5
    _is_zh=u.InternationalizationLibrary.get_current_language() in ZH
    if not _is_zh:
        return
    if _pending is None or (not _pending and now>=_recheck):
        try:
            paths=_paths(u)
            if paths is not None:
                _pending=[p for p in paths if p not in _scanned]
                _recheck=now+30.0
            else:
                _pending=None
        except Exception as e:
            _warn(u,'扫描控件失败',e)
            _pending=[]
            _recheck=now+30.0
        if _pending is None:
            _next=now+0.25
            return
    while _pending:
        path=_pending.pop()
        try:
            n=_load_widget(u,path)
            _scanned.add(path)
            if n:
                u.log('[UE5中文助手] %s 已汉化 %d 个文本键'%(path.stem,n))
        except Exception as e:
            _warn(u,'跳过 '+path.stem,e)
        if time.monotonic()-now>0.006 and _pending:
            _next=0
            return
    try:
        _tabs(u)
    except Exception as e:
        _warn(u,'选项卡翻译失败',e)
    try:
        n=_boxes(u)
        if n:
            u.log('[UE5中文助手] 已接入 %d 个默认下拉框'%n)
    except Exception as e:
        _warn(u,'下拉框检测失败',e)


def install():
    global _handle,_pending,_next
    import unreal as u
    load_terms()
    _scanned.clear()
    _special.clear()
    _panel_stamps.clear()
    _pending=None
    _next=0
    if _handle is None:
        _handle=u.register_slate_pre_tick_callback(_tick)
    _tick(0)
    u.log('[UE5中文助手] 通用控件汉化已启动')
