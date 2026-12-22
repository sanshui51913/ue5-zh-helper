#include "ZhWidgetDisplayLibrary.h"
#include "Components/ComboBoxString.h"
#include "Framework/Docking/TabManager.h"
#include "Layout/Children.h"
#include "LevelEditor.h"
#include "Modules/ModuleManager.h"
#include "Widgets/Docking/SDockTab.h"
#include "Widgets/Text/STextBlock.h"

IMPLEMENT_MODULE(FDefaultModuleImpl, ZhWidgetDisplay)

namespace
{
    // Visit already-built children only. Never create widgets or enter editable text.
    void Visit(const TSharedPtr<SWidget>& Node, TFunctionRef<void(STextBlock&)> Fn, int Depth = 0)
    {
        if (!Node || Depth > 60) return;
        const FName Kind = Node->GetType();
        if (Kind == TEXT("STextBlock"))
        {
            Fn(static_cast<STextBlock&>(*Node));
            return;
        }
        if (Kind == TEXT("SEditableText") || Kind == TEXT("SEditableTextBox") ||
            Kind == TEXT("SMultiLineEditableText") || Kind == TEXT("SMenuAnchor")) return;
        if (FChildren* Kids = Node->GetChildren())
        {
            for (int32 Index = 0; Index < Kids->Num(); ++Index)
                Visit(Kids->GetChildAt(Index), Fn, Depth + 1);
        }
    }
}

bool UZhWidgetDisplayLibrary::TranslateSelection(UComboBoxString* Box, const FString& Source, const FString& Translation)
{
    if (!IsValid(Box) || Box->IsTemplate() || Box->IsDesignTime() || Box->IsOpen() ||
        Source.IsEmpty() || Translation.IsEmpty() || Box->GetSelectedOption() != Source) return false;

    // The list popup is closed. Only replace the single default caption with an exact match.
    STextBlock* Caption = nullptr;
    int32 Count = 0;
    Visit(Box->GetCachedWidget(), [&](STextBlock& Label) {
        if (Label.GetText().ToString() == Source) { Caption = &Label; ++Count; }
    });
    if (Count != 1) return false;
    Caption->SetText(FText::AsCultureInvariant(Translation));
    return true;
}

TArray<FString> UZhWidgetDisplayLibrary::VisibleLabels(UWidget* Root)
{
    TArray<FString> Results;
    if (IsValid(Root))
        Visit(Root->GetCachedWidget(), [&](STextBlock& Label) { Results.Add(Label.GetText().ToString()); });
    return Results;
}

int32 UZhWidgetDisplayLibrary::TranslateFoley(UWidget* Root, const TMap<FString,FString>& Labels)
{
    if (!IsValid(Root) || Root->IsTemplate() || Root->IsDesignTime() ||
        Root->GetClass()->GetName() != TEXT("EUW_MetaSoundPresetCreator_Foley_C")) return 0;
    int32 Changed = 0;
    Visit(Root->GetCachedWidget(), [&](STextBlock& Label) {
        const FString Original = Label.GetText().ToString();
        if (const FString* Value = Labels.Find(Original))
        {
            if (!Value->IsEmpty() && Original != *Value)
            {
                Label.SetText(FText::AsCultureInvariant(*Value));
                ++Changed;
            }
        }
    });
    return Changed;
}

FString UZhWidgetDisplayLibrary::TranslateTab(FName TabId, const FString& Source, const FString& Translation)
{
    if (TabId.IsNone()) return {};
    TSharedPtr<SDockTab> Tab;
    if (auto* Editor = FModuleManager::GetModulePtr<FLevelEditorModule>("LevelEditor"))
    {
        if (auto Tabs = Editor->GetLevelEditorTabManager())
            Tab = Tabs->FindExistingLiveTab(FTabId(TabId));
    }
    if (!Tab) Tab = FGlobalTabmanager::Get()->FindExistingLiveTab(FTabId(TabId));
    if (!Tab) return {};
    if (!Source.IsEmpty() && !Translation.IsEmpty() && Tab->GetTabLabel().ToString() == Source)
        Tab->SetLabel(FText::AsCultureInvariant(Translation));
    return Tab->GetTabLabel().ToString();
}
