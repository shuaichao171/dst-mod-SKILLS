-- 反例：故意引用不存在的动画和物品栏贴图，用来确认检测会报失败
local function fn()
    local inst = CreateEntity()
    inst.entity:AddTransform()
    inst.entity:AddAnimState()
    inst.entity:AddNetwork()
    MakeInventoryPhysics(inst)

    inst.AnimState:SetBank("altwf_missing_bank")
    inst.AnimState:SetBuild("altwf_missing_build")
    inst.AnimState:PlayAnimation("idle")

    inst.entity:SetPristine()
    if not TheWorld.ismastersim then
        return inst
    end

    inst:AddComponent("inventoryitem")
    inst.components.inventoryitem.imagename = "altwf_missing"
    return inst
end

return Prefab("altwf_broken_item", fn)
