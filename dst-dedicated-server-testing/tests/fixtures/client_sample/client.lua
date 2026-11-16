-- 客户端：纯客户端模组、UI、物品栏/制作栏贴图、手持贴图、地面动画与贴地、模组 RPC，并截图
TEST.WaitSignal("setup_done", 30, function(setup)
    local controls = ThePlayer.HUD.controls

    -- 纯客户端模组（文字来自 --mod-config 写入的客户端配置）
    TEST.Equal("client-only mod loaded", ALTWF_CLIENT_MOD_LOADED, true)
    TEST.CheckWidget("client badge", controls.altwf_client_badge, { text = "CLIENT MOD ALT" })

    -- UI
    TEST.CheckWidget("sample panel", controls.altwf_sample_panel, { text = "ALTWF SAMPLE PANEL" })
    TEST.CheckWidget("sample panel bg", controls.altwf_sample_panel.bg)

    TEST.WaitFor("items replicated", function()
        local it = ThePlayer.replica.inventory:GetEquippedItem(EQUIPSLOTS.HANDS)
        return it ~= nil and it.prefab == "altwf_sample_spear"
            and TEST.FindEntityAt("altwf_sample_spear", setup.ground.x, setup.ground.z) ~= nil
            and TEST.FindEntityAt("altwf_sample_spear", setup.contact.x, setup.contact.z) ~= nil
    end, 10, function()
        local held = ThePlayer.replica.inventory:GetEquippedItem(EQUIPSLOTS.HANDS)
        local ground = TEST.FindEntityAt("altwf_sample_spear", setup.ground.x, setup.ground.z)
        local contact = TEST.FindEntityAt("altwf_sample_spear", setup.contact.x, setup.contact.z)

        -- 物品栏贴图、手持贴图、制作栏图标
        TEST.CheckInventoryImage("held item", held)
        TEST.CheckSymbolOverride("player hand", ThePlayer, "swap_object", "swap_spear", "swap_spear")
        TEST.CheckRecipeIcon("sample spear", "altwf_sample_spear")

        -- 地面动画；玩家脚下那一个以脚底为基准检查贴地
        TEST.CheckAnim("ground spear", ground, { bank = "spear", build = "swap_spear", anim = "idle" })
        TEST.CheckGroundContact("spear at feet", contact)

        -- 模组 RPC：客户端 → 服务端 → 客户端
        SendModRPCToServer(GetModRPC("altwf_sample", "ping"), 3)
        TEST.Signal("rpc_sent")
        TEST.WaitSignal("rpc_ack", 15, function()
            TEST.WaitFor("client received pong", function() return ThePlayer.altwf_pong == 6 end, 10, function()
                TEST.Equal("client received pong", ThePlayer.altwf_pong, 6)

                -- 截图：HUD → 地面物品 → 玩家脚下贴地 → 手持 → 制作栏
                TEST.Shot("hud", nil, function()
                    TEST.FocusCamera(10)
                    TEST.Shot("ground_item", { target = ground, half = 140, height = 0.8, settle = 1 }, function()
                        TEST.Shot("ground_contact", { target = ThePlayer, half = 120, height = 0.4 }, function()
                            TEST.Shot("held_item", { target = ThePlayer, half = 180, height = 1.5 }, function()
                                TEST.OpenCrafting("altwf_sample_spear")
                                TEST.Shot("crafting", { settle = 1 }, function()
                                    TEST.CloseCrafting()
                                    TEST.Signal("client_finished")
                                    TEST.Done("client")
                                end)
                            end)
                        end)
                    end)
                end)
            end)
        end)
    end)
end)
