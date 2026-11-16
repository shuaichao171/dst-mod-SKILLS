-- 客户端测试样例：HUD 面板、物品（地面动画/物品栏贴图/手持贴图）、配方图标、模组 RPC
PrefabFiles = { "altwf_sample_spear", "altwf_broken_item" }

local STRINGS = GLOBAL.STRINGS
STRINGS.NAMES.ALTWF_SAMPLE_SPEAR = "Sample Spear"
STRINGS.NAMES.ALTWF_BROKEN_ITEM = "Broken Item"

AddRecipe2("altwf_sample_spear", { Ingredient("twigs", 1) }, GLOBAL.TECH.NONE, { image = "spear.tex" }, { "WEAPONS" })

-- 模组 RPC：客户端发 ping(n) → 服务端累计并回 pong(n*2)
AddModRPCHandler("altwf_sample", "ping", function(player, n)
    if type(n) ~= "number" then return end
    player.altwf_pings = (player.altwf_pings or 0) + n
    SendModRPCToClient(GetClientModRPC("altwf_sample", "pong"), player.userid, n * 2)
end)

AddClientModRPCHandler("altwf_sample", "pong", function(v)
    if GLOBAL.ThePlayer ~= nil then GLOBAL.ThePlayer.altwf_pong = v end
end)

-- HUD 面板
local Widget = GLOBAL.require("widgets/widget")
local Image = GLOBAL.require("widgets/image")
local Text = GLOBAL.require("widgets/text")

AddClassPostConstruct("widgets/controls", function(self)
    local panel = self.top_root:AddChild(Widget("altwf_sample_panel"))
    panel:SetPosition(0, -120)
    panel.bg = panel:AddChild(Image("images/global.xml", "square.tex"))
    panel.bg:SetSize(420, 90)
    panel.bg:SetTint(0.1, 0.2, 0.5, 0.85)
    panel.label = panel:AddChild(Text(GLOBAL.UIFONT, 36, "ALTWF SAMPLE PANEL"))
    panel.label:SetColour(1, 0.9, 0.3, 1)
    self.altwf_sample_panel = panel
end)
