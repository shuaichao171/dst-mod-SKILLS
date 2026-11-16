-- 服务端：给测试玩家准备物品，检查客户端发来的模组 RPC，等客户端截完图再结束（结束时会移除生成的物品）
local p = TEST.player
TEST.Check("test player joined", p ~= nil and p:IsValid())

-- 一个放在玩家旁边（单独看地面动画），一个放在玩家脚下（以脚底为地面基准查贴地）
local ground = TEST.SpawnNearPlayer("altwf_sample_spear", 2.5, 0)
local contact = TEST.SpawnAtPlayer("altwf_sample_spear")
TEST.Check("ground items spawned", ground ~= nil and contact ~= nil)
local held = TEST.Equip("altwf_sample_spear")
TEST.Check("item equipped", p.components.inventory:GetEquippedItem(EQUIPSLOTS.HANDS) == held)

local function pos(inst)
    local x, _, z = inst.Transform:GetWorldPosition()
    return { x = x, z = z }
end

TEST.Signal("setup_done", { ground = pos(ground), contact = pos(contact) })
TEST.WaitSignal("rpc_sent", 30, function()
    TEST.After(0.5, function()
        TEST.Equal("server received mod RPC ping", p.altwf_pings, 3)
        TEST.Signal("rpc_ack")
        TEST.WaitSignal("client_finished", 120, function()
            TEST.Done("server")
        end)
    end)
end)
