-- 反例服务端：生成缺资源的物品（地面一个、背包一个），并在玩家脚下放一只停住的蚊子（飞行生物，画面悬空）
TEST.SpawnNearPlayer("altwf_broken_item", 2.5, 0)
TEST.Give("altwf_broken_item")
local b = TEST.SpawnAtPlayer("mosquito")
if b ~= nil then
    b:StopBrain()
    if b.Physics ~= nil then b.Physics:Stop() end
    if b.components.combat ~= nil then b.components.combat:SetTarget(nil) end
end
TEST.Check("negative fixtures spawned", b ~= nil)
TEST.Signal("setup_done")
TEST.WaitSignal("client_finished", 60, function() TEST.Done("server") end)
