#pragma once
#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "ZhWidgetDisplayLibrary.generated.h"

class UComboBoxString;
class UWidget;

/** Operates on existing Slate presentation only. No asset or selection setters. */
UCLASS()
class ZHWIDGETDISPLAY_API UZhWidgetDisplayLibrary : public UBlueprintFunctionLibrary
{
    GENERATED_BODY()
public:
    UFUNCTION(BlueprintCallable, Category="ZH Display")
    static bool TranslateSelection(UComboBoxString* Box, const FString& Source, const FString& Translation);

    UFUNCTION(BlueprintCallable, Category="ZH Display")
    static TArray<FString> VisibleLabels(UWidget* Root);

    UFUNCTION(BlueprintCallable, Category="ZH Display")
    static int32 TranslateFoley(UWidget* Root, const TMap<FString,FString>& Labels);

    UFUNCTION(BlueprintCallable, Category="ZH Display")
    static FString TranslateTab(FName TabId, const FString& Source, const FString& Translation);
};
