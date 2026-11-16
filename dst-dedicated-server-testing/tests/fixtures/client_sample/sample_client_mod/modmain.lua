-- 纯客户端模组样例：在 HUD 左下加一个徽标，文字来自模组配置
GLOBAL.ALTWF_CLIENT_MOD_LOADED = true
local Text = GLOBAL.require("widgets/text")
local badge_text = GetModConfigData("badge_text")

AddClassPostConstruct("widgets/controls", function(self)
    local badge = self.bottom_root:AddChild(Text(GLOBAL.UIFONT, 32, badge_text))
    badge:SetPosition(0, 140)
    badge:SetColour(0.4, 1, 0.4, 1)
    self.altwf_client_badge = badge
end)
