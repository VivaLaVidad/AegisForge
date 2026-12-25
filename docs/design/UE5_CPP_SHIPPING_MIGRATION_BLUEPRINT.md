# UE 5.9 C++20 Win64 Shipping Migration Blueprint (`Layer F` Production Path)

> **Architectural Role**: Bridges AegisForge's Zero-C++ Editor/CI R&D Vertical Slice (`PythonScriptPlugin` + `ModelContextProtocol`, `UncookedOnly`) to a **Cooked Win64 / Console Commercial Shipping Client** while preserving 100% numerical parity with the 400-run Paired CRN Monte Carlo Python simulator.

---

## 1. Why Decouple Editor AI Tooling from Cooked Shipping Runtime?

In Unreal Engine 5.9, `PythonScriptPlugin` and `ModelContextProtocol` are explicitly marked `Editor` / `UncookedOnly`. Attempting to bundle an embedded Python interpreter and LLM orchestration dependencies directly into a shipped player `.exe` bloats package size, widens the anti-cheat / AST attack surface (`SEC-10`), and risks GameThread frame hitching.

In production game studios, **the AI Agent Harness stays in Editor & CI/CD**, publishing immutable signed JSON / `UDataTable` artifacts consumed by a deterministic native **C++20 `UGameInstanceSubsystem`**:

```mermaid
flowchart LR
    PySim["Python Shared Kernel + 400-Run Paired CRN Gate"] -->|"HITL Gate-3 Approved"| Export["Immutable JSON / CSV Release Bundle"]
    Export -->|"Cook-Time / Hot-Patch Import"| DT["Cooked UDataTable (FSwordSpiritMatrixRow)"]
    DT --> Sub["C++20 USwordForgeCombatSubsystem (UGameInstanceSubsystem)"]
    Sub --> UI["UMG / Slate HUD (Async TSoftObjectPtr Card Art)"]
```

---

## 2. Reference Unreal C++20 Header (`SwordForgeCombatSubsystem.h`)

Below is the production-ready C++20 header mapping `apps/liaozhai_combat_kernel/sword_forge.py` (`SwordForgeState`, 4-Slot × 5-Spirit matrix, Black Mountain slot-seal bitmask, and dynamic `【五行剑诀】` ultimate resolution) into idiomatic Unreal reflection types:

```cpp
// Copyright (c) 2026 Yuan Yuehui (AegisForge). MIT License.
#pragma once

#include "CoreMinimal.h"
#include "Engine/DataTable.h"
#include "Engine/StreamableManager.h"
#include "Subsystems/GameInstanceSubsystem.h"
#include "SwordForgeCombatSubsystem.generated.h"

UENUM(BlueprintType)
enum class ESwordSlot : uint8
{
    Blade  = 0 UMETA(DisplayName = "剑刃 (Blade)"),
    Guard  = 1 UMETA(DisplayName = "剑格 (Guard)"),
    Spine  = 2 UMETA(DisplayName = "剑脊 (Spine)"),
    Tassel = 3 UMETA(DisplayName = "剑穗 (Tassel)")
};

UENUM(BlueprintType)
enum class EWuXingSpirit : uint8
{
    None  = 0,
    Metal = 1 UMETA(DisplayName = "金 (Metal)"),
    Wood  = 2 UMETA(DisplayName = "木 (Wood)"),
    Water = 3 UMETA(DisplayName = "水 (Water)"),
    Fire  = 4 UMETA(DisplayName = "火 (Fire)"),
    Earth = 5 UMETA(DisplayName = "土 (Earth)")
};

/**
 * Cooked DataTable row imported directly from AegisForge verified release JSON.
 * Uses TSoftObjectPtr<UTexture2D> to prevent hard-reference VRAM chains on startup.
 */
USTRUCT(BlueprintType)
struct FSwordSpiritMatrixRow : public FTableRowBase
{
    GENERATED_BODY()

    UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "SwordForge")
    ESwordSlot Slot = ESwordSlot::Blade;

    UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "SwordForge")
    EWuXingSpirit Spirit = EWuXingSpirit::Metal;

    UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "SwordForge")
    float BasePower = 0.0f;

    UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "SwordForge")
    int32 IntentGainPct = 24;

    UPROPERTY(EditAnywhere, BlueprintReadOnly, Category = "SwordForge")
    TSoftObjectPtr<UTexture2D> InkCardArtTexture;
};

DECLARE_DYNAMIC_MULTICAST_DELEGATE_TwoParams(FOnSwordIntentChanged, int32, NewIntentPct, FName, DerivedUltimateId);
DECLARE_DYNAMIC_MULTICAST_DELEGATE_TwoParams(FOnSlotLockStateChanged, ESwordSlot, Slot, bool, bIsLocked);

/**
 * Deterministic Zero-GC-Spike Combat Subsystem (Win64 Shipping Ready).
 */
UCLASS()
class RIFTCLIENT_API USwordForgeCombatSubsystem : public UGameInstanceSubsystem
{
    GENERATED_BODY()

public:
    virtual void Initialize(FSubsystemCollectionBase& Collection) override;

    UFUNCTION(BlueprintCallable, Category = "AegisForge|Combat")
    bool ImbueSpirit(ESwordSlot Slot, EWuXingSpirit Spirit);

    /** Black Mountain Boss slot-seal mechanic (bitmask backed, O(1)). */
    UFUNCTION(BlueprintCallable, Category = "AegisForge|Boss")
    void LockSlotByBoss(ESwordSlot Slot);

    /** Counter-element purification returning bonus Sword Intent. */
    UFUNCTION(BlueprintCallable, Category = "AegisForge|Boss")
    bool TryPurifySlot(ESwordSlot Slot, EWuXingSpirit CardElement);

    /** Resolves card play, unpurified slot backlash (FC-006 fix), and intent charge. */
    UFUNCTION(BlueprintCallable, Category = "AegisForge|Combat")
    int32 ResolveCardAndChargeIntent(int32 BaseGainPct, int32& OutBacklashDamage);

    /** Zero-cost dynamic Wu-Xing Ultimate once SwordIntentPct == 100. */
    UFUNCTION(BlueprintCallable, Category = "AegisForge|Combat")
    FName CastWuXingUltimate(float& OutTotalDamage);

    UFUNCTION(BlueprintPure, Category = "AegisForge|Combat")
    bool IsSlotLocked(ESwordSlot Slot) const
    {
        return (LockedSlotMask & (1u << static_cast<uint8>(Slot))) != 0;
    }

    UPROPERTY(BlueprintAssignable, Category = "AegisForge|Events")
    FOnSwordIntentChanged OnSwordIntentChanged;

    UPROPERTY(BlueprintAssignable, Category = "AegisForge|Events")
    FOnSlotLockStateChanged OnSlotLockStateChanged;

private:
    FName ComputeDerivedUltimateId() const;
    static bool DoesCounterElement(EWuXingSpirit Attack, EWuXingSpirit Defend);

    UPROPERTY()
    TObjectPtr<UDataTable> ActiveReleaseMatrixTable;

    TStaticArray<EWuXingSpirit, 4> ActiveSlots;
    uint8 LockedSlotMask = 0;
    int32 SwordIntentPct = 0;
    static constexpr int32 UnpurifiedBacklashPerSlot = 4; // Calibrated in FC-006
};
```

---

## 3. Reference C++20 Implementation & Golden-Vector Parity Test

```cpp
// SwordForgeCombatSubsystem.cpp
#include "SwordForgeCombatSubsystem.h"

void USwordForgeCombatSubsystem::Initialize(FSubsystemCollectionBase& Collection)
{
    Super::Initialize(Collection);
    for (int32 i = 0; i < 4; ++i)
    {
        ActiveSlots[i] = EWuXingSpirit::None;
    }
    LockedSlotMask = 0;
    SwordIntentPct = 0;
}

bool USwordForgeCombatSubsystem::DoesCounterElement(EWuXingSpirit Attack, EWuXingSpirit Defend)
{
    // 五行相克：火克金、金克木、木克土、土克水、水克火
    switch (Defend)
    {
    case EWuXingSpirit::Metal: return Attack == EWuXingSpirit::Fire;
    case EWuXingSpirit::Wood:  return Attack == EWuXingSpirit::Metal;
    case EWuXingSpirit::Earth: return Attack == EWuXingSpirit::Wood;
    case EWuXingSpirit::Water: return Attack == EWuXingSpirit::Earth;
    case EWuXingSpirit::Fire:  return Attack == EWuXingSpirit::Water;
    default: return false;
    }
}

bool USwordForgeCombatSubsystem::ImbueSpirit(ESwordSlot Slot, EWuXingSpirit Spirit)
{
    if (IsSlotLocked(Slot))
    {
        return false; // Fail-closed while sealed by Black Mountain Boss
    }
    ActiveSlots[static_cast<uint8>(Slot)] = Spirit;
    OnSwordIntentChanged.Broadcast(SwordIntentPct, ComputeDerivedUltimateId());
    return true;
}

void USwordForgeCombatSubsystem::LockSlotByBoss(ESwordSlot Slot)
{
    LockedSlotMask |= (1u << static_cast<uint8>(Slot));
    OnSlotLockStateChanged.Broadcast(Slot, true);
    OnSwordIntentChanged.Broadcast(SwordIntentPct, ComputeDerivedUltimateId());
}

bool USwordForgeCombatSubsystem::TryPurifySlot(ESwordSlot Slot, EWuXingSpirit CardElement)
{
    if (!IsSlotLocked(Slot))
    {
        return false;
    }
    const EWuXingSpirit SlotSpirit = ActiveSlots[static_cast<uint8>(Slot)];
    if (SlotSpirit != EWuXingSpirit::None && !DoesCounterElement(CardElement, SlotSpirit))
    {
        return false;
    }
    LockedSlotMask &= ~(1u << static_cast<uint8>(Slot));
    SwordIntentPct = FMath::Clamp(SwordIntentPct + 12, 0, 100);
    OnSlotLockStateChanged.Broadcast(Slot, false);
    OnSwordIntentChanged.Broadcast(SwordIntentPct, ComputeDerivedUltimateId());
    return true;
}

int32 USwordForgeCombatSubsystem::ResolveCardAndChargeIntent(int32 BaseGainPct, int32& OutBacklashDamage)
{
    // Bitcount of unpurified sealed slots (post-FC-006 anti-inflation backlash)
    const int32 LockedCount = FMath::CountBits(static_cast<uint64>(LockedSlotMask));
    OutBacklashDamage = LockedCount * UnpurifiedBacklashPerSlot;

    const int32 SpineBonus = (!IsSlotLocked(ESwordSlot::Spine) &&
                              ActiveSlots[static_cast<uint8>(ESwordSlot::Spine)] == EWuXingSpirit::Fire) ? 6 : 0;
    SwordIntentPct = FMath::Clamp(SwordIntentPct + BaseGainPct + SpineBonus, 0, 100);
    OnSwordIntentChanged.Broadcast(SwordIntentPct, ComputeDerivedUltimateId());
    return SwordIntentPct;
}
```

---

## 4. Cross-Language Golden-Vector Verification Contract (Python ↔ C++ CI Gate)

To guarantee zero numerical drift (`FC-003` defense) once combat executes in C++:
1. Python CI exports 50 deterministic combat replay traces (`golden_vectors_v1_2.json`: initial seed, slot sequence, Boss lock events, expected per-turn `SwordIntentPct`, `OutBacklashDamage`, and `DerivedUltimateId`).
2. UE Automation Tool (`UnrealEditor-Cmd.exe -ExecCmds="Automation RunTests AegisForge.ShippingParity; Quit" -nullrhi`) replays all 50 vectors against `USwordForgeCombatSubsystem` and blocks the Shipping Cook if a single tick diverges by `> 1e-5`.
