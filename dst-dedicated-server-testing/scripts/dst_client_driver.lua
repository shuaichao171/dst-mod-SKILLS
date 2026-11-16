-- dst_client_run.py 的驱动模组模板（modmain.lua）。运行时替换 %占位符% 后写入临时模组目录；never publish.
-- all_clients_require_mod：专服加载后，测试客户端进服时会从同一个 mods/ 目录自动临时启用它。
GLOBAL.setmetatable(env, { __index = function(t, k) return GLOBAL.rawget(GLOBAL, k) end })
local json = GLOBAL.require("json")

local RUN_ID = "%RUN_ID%"
local START_DELAY = %START_DELAY%
local CHARACTER = "%CHARACTER%"
local HAS_SERVER = %HAS_SERVER%
local HAS_CLIENT = %HAS_CLIENT%
local TAG = "[ALTTEST " .. RUN_ID .. "] "
local NS = "altwf_client_driver"
local IS_DEDICATED = TheNet:IsDedicated()

local function emit(kind, data)
    local ok, s = pcall(json.encode, data or {})
    print(TAG .. kind .. " " .. (ok and s or '{"encode_error":true}'))
end

local T = { run_id = RUN_ID, side = IS_DEDICATED and "server" or "client", passed = 0, failed = 0,
            done = false, spawned = {}, _signals = {}, _waiters = {} }
TEST = T

-- ------------------------------------------------------------ 通用断言

function T.Log(msg) emit("LOG", { msg = tostring(msg) }) end

function T.Check(name, ok, detail)
    if T.done then return ok end
    ok = ok and true or false
    if ok then T.passed = T.passed + 1 else T.failed = T.failed + 1 end
    emit("CHECK", { name = tostring(name), ok = ok, detail = detail ~= nil and tostring(detail) or nil })
    return ok
end

function T.Equal(name, actual, expected)
    return T.Check(name, actual == expected, "actual=" .. tostring(actual) .. " expected=" .. tostring(expected))
end

function T.Near(name, actual, expected, eps)
    eps = eps or 1e-4
    local ok = type(actual) == "number" and type(expected) == "number" and math.abs(actual - expected) <= eps
    return T.Check(name, ok, "actual=" .. tostring(actual) .. " expected=" .. tostring(expected) .. " eps=" .. tostring(eps))
end

function T.Metric(name, value) emit("METRIC", { name = tostring(name), value = value }) end

local function guarded(fn, ...)
    local ok, err = pcall(fn, ...)
    if not ok then T.Error(err) end
end

function T.After(seconds, fn)
    return TheWorld:DoTaskInTime(seconds, function() guarded(fn) end)
end

-- 每 interval 秒检查 predicate()，为真时调用 fn；超时记一条失败断言并结束本端
function T.WaitFor(name, predicate, timeout, fn, interval)
    local t0 = GetTime()
    local task
    task = TheWorld:DoPeriodicTask(interval or 0.1, function()
        local ok, res = pcall(predicate)
        if not ok then task:Cancel(); T.Error(res); return end
        if res then
            task:Cancel()
            guarded(fn)
        elseif GetTime() - t0 > (timeout or 10) then
            task:Cancel()
            T.Check(name, false, "timeout " .. tostring(timeout or 10) .. "s")
            T.Done("wait timeout: " .. tostring(name))
        end
    end)
    return task
end

function T.Cleanup()
    for _, inst in ipairs(T.spawned) do
        if inst:IsValid() then inst:Remove() end
    end
    T.spawned = {}
end

function T.Done(note)
    if T.done then return end
    T.done = true
    pcall(T.Cleanup)
    emit("DONE", { passed = T.passed, failed = T.failed, note = note ~= nil and tostring(note) or nil })
end

function T.Error(err)
    if T.done then return end
    emit("SCRIPT_ERROR", { error = tostring(err) })
    T.failed = T.failed + 1
    T.Done("script error")
end

function T.Invalid(reason)
    if T.done then return end
    emit("INVALID", { reason = tostring(reason) })
    T.Done("invalid")
end

-- ------------------------------------------------------------ 跨端信号（驱动自带 RPC，用于两端脚本同步）

local function decode(s)
    if type(s) ~= "string" then return nil end
    local ok, v = pcall(json.decode, s)
    return ok and v or nil
end

local function deliver(name, data)
    emit("SIGNAL_IN", { name = name })
    local ws = T._waiters[name]
    if ws ~= nil and #ws > 0 then
        local w = table.remove(ws, 1)
        w.task:Cancel()
        guarded(w.fn, data)
    else
        T._signals[name] = T._signals[name] or {}
        table.insert(T._signals[name], data)
    end
end

AddModRPCHandler(NS, "signal", function(player, name, data)
    if type(name) ~= "string" or (T.player ~= nil and player ~= T.player) then return end
    deliver(name, decode(data))
end)

AddClientModRPCHandler(NS, "signal", function(name, data)
    if type(name) ~= "string" then return end
    deliver(name, decode(data))
end)

function T.Signal(name, data)
    local payload = json.encode(data or {})
    if IS_DEDICATED then
        if T.player == nil or not T.player:IsValid() then
            T.Error("TEST.Signal: 测试玩家不在线")
            return
        end
        SendModRPCToClient(GetClientModRPC(NS, "signal"), T.player.userid, name, payload)
    else
        SendModRPCToServer(GetModRPC(NS, "signal"), name, payload)
    end
    emit("SIGNAL_OUT", { name = name })
end

function T.WaitSignal(name, timeout, fn)
    local q = T._signals[name]
    if q ~= nil and #q > 0 then
        local data = table.remove(q, 1)
        TheWorld:DoTaskInTime(0, function() guarded(fn, data) end)
        return
    end
    local w = { fn = fn }
    w.task = TheWorld:DoTaskInTime(timeout or 30, function()
        local ws = T._waiters[name]
        for i, v in ipairs(ws or {}) do
            if v == w then table.remove(ws, i) break end
        end
        T.Check("signal received: " .. name, false, "timeout " .. tostring(timeout or 30) .. "s")
        T.Done("signal timeout: " .. name)
    end)
    T._waiters[name] = T._waiters[name] or {}
    table.insert(T._waiters[name], w)
end

-- ------------------------------------------------------------ 服务端

if IS_DEDICATED then
    function T.Spawn(prefab, x, z)
        local inst = SpawnPrefab(prefab)
        if inst == nil then return nil end
        if inst.Transform ~= nil then
            if x == nil and T.player ~= nil then
                local px, _, pz = T.player.Transform:GetWorldPosition()
                x, z = px + 2, pz
            end
            if x ~= nil then inst.Transform:SetPosition(x, 0, z or 0) end
        end
        table.insert(T.spawned, inst)
        return inst
    end

    -- 在测试玩家身边 (dx, dz) 处生成
    function T.SpawnNearPlayer(prefab, dx, dz)
        local px, _, pz = T.player.Transform:GetWorldPosition()
        return T.Spawn(prefab, px + (dx or 2), pz + (dz or 0))
    end

    -- 生成在玩家脚下同一位置：客户端可用玩家脚底作地面基准，检查物品动画是否贴地
    function T.SpawnAtPlayer(prefab)
        return T.SpawnNearPlayer(prefab, 0, 0)
    end

    function T.Give(prefab)
        local item = T.Spawn(prefab)
        if item ~= nil then T.player.components.inventory:GiveItem(item) end
        return item
    end

    function T.Equip(prefab)
        local item = T.Spawn(prefab)
        if item ~= nil then T.player.components.inventory:Equip(item) end
        return item
    end

    AddSimPostInit(function()
        if not TheWorld.ismastersim then return end
        emit("READY", { dedicated = true })
        TheWorld:ListenForEvent("ms_playerjoined", function(world, player)
            if T.player ~= nil then return end
            T.player = player
            emit("PLAYER_JOINED", { userid = player.userid, prefab = player.prefab })
            if HAS_SERVER then
                TheWorld:DoTaskInTime(START_DELAY, function()
                    emit("START", {})
                    guarded(modimport, "scripts/altwf_server.lua")
                end)
            end
        end)
    end)
    return
end

-- ------------------------------------------------------------ 客户端

emit("CLIENT_MOD_LOADED", { online = TheNet:IsOnlineMode() })

-- 自动选人：跳过选角色界面
AddClassPostConstruct("screens/redux/lobbyscreen", function(self)
    emit("LOBBY", { has_cb = self.cb ~= nil })
    self.inst:DoTaskInTime(1, function()
        if self.cb ~= nil then
            emit("LOBBY_PICK", { char = CHARACTER })
            self.cb(CHARACTER, CHARACTER .. "_none")
        end
    end)
end)

local function atlas_has(atlas, image)
    if atlas == nil or image == nil then
        return false, "atlas=" .. tostring(atlas) .. " image=" .. tostring(image)
    end
    local path = softresolvefilepath(atlas) or (kleifileexists(atlas) and atlas) or nil
    if path == nil then return false, "atlas 文件不存在: " .. tostring(atlas) end
    return TheSim:AtlasContains(path, image) == true, path .. " : " .. tostring(image)
end
T.AtlasHas = atlas_has

-- 控件自身或子孙中第一个文字控件的文字（容器控件也能检查文字）
local function find_text(w, depth)
    if w.GetString ~= nil then return w:GetString() end
    if (depth or 0) >= 4 then return nil end
    for child in pairs(w.children or {}) do
        local s = find_text(child, (depth or 0) + 1)
        if s ~= nil then return s end
    end
end

-- 界面控件：可见、在屏幕内、可选文字
function T.WidgetInfo(w)
    local sw, sh = TheSim:GetScreenSize()
    local p = w:GetWorldPosition()
    local info = { visible = w:IsVisible(), x = p.x, y = p.y, screen_w = sw, screen_h = sh,
                   on_screen = p.x >= 0 and p.x <= sw and p.y >= 0 and p.y <= sh }
    info.text = find_text(w)
    if w.atlas ~= nil then info.atlas, info.texture = w.atlas, w.texture end
    return info
end

function T.CheckWidget(name, w, expect)
    if not T.Check(name .. " exists", w ~= nil) then return nil end
    local info = T.WidgetInfo(w)
    T.Check(name .. " visible", info.visible)
    T.Check(name .. " on screen", info.on_screen, string.format("%.0f,%.0f in %dx%d", info.x, info.y, info.screen_w, info.screen_h))
    if expect and expect.text ~= nil then T.Equal(name .. " text", info.text, expect.text) end
    if info.atlas ~= nil then
        local ok, detail = atlas_has(info.atlas, info.texture)
        T.Check(name .. " texture in atlas", ok, detail)
    end
    return info
end

-- 物品栏贴图：replica 给出的 atlas/image 能在图集中找到
function T.CheckInventoryImage(name, ent)
    local inv = ent ~= nil and ent.replica.inventoryitem or nil
    if not T.Check(name .. " has inventoryitem", inv ~= nil) then return end
    local atlas, image = inv:GetAtlas(), inv:GetImage()
    local ok, detail = atlas_has(atlas, image)
    T.Check(name .. " inventory image", ok, detail)
    return atlas, image
end

-- 制作栏图标：配方 atlas/image 能在图集中找到
function T.CheckRecipeIcon(name, recipe_name)
    local recipe = AllRecipes[recipe_name]
    if not T.Check(name .. " recipe exists", recipe ~= nil, recipe_name) then return end
    local ok, atlas = pcall(recipe.GetAtlas, recipe)
    local ok2, detail = atlas_has(ok and atlas or nil, recipe.image)
    T.Check(name .. " recipe icon", ok2, detail)
end

-- 动画：bank/build/anim 与可见包围盒（客户端实体）
function T.AnimInfo(ent)
    local a = ent.AnimState
    local x1, y1, x2, y2 = a:GetVisualBB()
    return { build = a:GetBuild(), bank = a:GetCurrentBankName(), bb = { x1, y1, x2, y2 },
             frame = a:GetCurrentAnimationFrame(), length = a:GetCurrentAnimationLength() }
end

function T.CheckAnim(name, ent, expect)
    if not T.Check(name .. " has AnimState", ent ~= nil and ent.AnimState ~= nil) then return end
    local info = T.AnimInfo(ent)
    expect = expect or {}
    if expect.build ~= nil then T.Equal(name .. " build", info.build, expect.build) end
    if expect.bank ~= nil then T.Equal(name .. " bank", info.bank, expect.bank) end
    if expect.anim ~= nil then T.Check(name .. " anim " .. expect.anim, ent.AnimState:IsCurrentAnimation(expect.anim)) end
    local bb = info.bb
    T.Check(name .. " visual bbox", bb[1] ~= nil and bb[3] > bb[1] and bb[4] > bb[2],
        string.format("%s,%s,%s,%s", tostring(bb[1]), tostring(bb[2]), tostring(bb[3]), tostring(bb[4])))
    T.Check(name .. " anim length > 0", (info.length or 0) > 0, info.length)
    T.Metric(name .. " anim", info)
    return info
end

-- 贴地检查：物品放在参照实体（默认玩家）脚下，截图里用脚底人工比对；数值判定以地面平面为准。
-- GetVisualBB 的 y 轴向下为正，第 4 个值是当前帧画面最低点（相对实体原点，原点即地面，玩家脚底也画在这里）。
-- 最低点离地面不超过 tolerance（默认 0.15）算贴地：正值 = 陷进地面，负值 = 悬空。
-- 参照实体自身的最低点会随姿势浮动（实测玩家 0.09～0.40），只作指标记录，不作判定基准。
function T.CheckGroundContact(name, ent, opts)
    opts = opts or {}
    local ref = opts.ref or ThePlayer
    local tol = opts.tolerance or 0.15
    if not T.Check(name .. " has AnimState", ent ~= nil and ent.AnimState ~= nil) then return end
    local _, _, _, bottom = ent.AnimState:GetVisualBB()
    local _, _, _, ref_bottom = ref.AnimState:GetVisualBB()
    local ix, _, iz = ent.Transform:GetWorldPosition()
    local rx, _, rz = ref.Transform:GetWorldPosition()
    local dist = math.sqrt((ix - rx) ^ 2 + (iz - rz) ^ 2)
    T.Metric(name .. " ground contact", { bottom = bottom, ref_bottom = ref_bottom, horizontal_distance = dist })
    T.Check(name .. " placed at ref position", dist <= (opts.max_distance or 0.5), string.format("%.2f", dist))
    T.Check(name .. " touches ground", math.abs(bottom) <= tol,
        string.format("bottom=%.3f tol=%.2f (+sunk / -floating); ref_bottom=%.3f", bottom, tol, ref_bottom))
    return bottom
end

-- 符号覆盖（手持贴图 swap_object 等）。引擎返回的是 build/symbol 的哈希，按 hash() 比较
local function same_hash(actual, expected)
    if type(actual) == "number" and type(expected) == "string" then return actual == hash(expected) end
    return actual == expected
end

function T.CheckSymbolOverride(name, ent, symbol, expect_build, expect_symbol)
    local build, sym = ent.AnimState:GetSymbolOverride(symbol)
    T.Check(name .. " override " .. symbol, build ~= nil, tostring(build) .. " / " .. tostring(sym))
    if expect_build ~= nil then
        T.Check(name .. " override build", same_hash(build, expect_build), tostring(build) .. " vs hash(" .. expect_build .. ")")
    end
    if expect_symbol ~= nil then
        T.Check(name .. " override symbol", same_hash(sym, expect_symbol), tostring(sym) .. " vs hash(" .. expect_symbol .. ")")
    end
    return build, sym
end

-- 在客户端找最近的指定 prefab 实体（不含背包里/手上等 INLIMBO 的）
function T.FindEntity(prefab, radius)
    local x, y, z = ThePlayer.Transform:GetWorldPosition()
    local best, bestd
    for _, e in ipairs(TheSim:FindEntities(x, y, z, radius or 30, nil, { "INLIMBO" })) do
        if e.prefab == prefab then
            local d = e:GetDistanceSqToInst(ThePlayer)
            if best == nil or d < bestd then best, bestd = e, d end
        end
    end
    return best
end

-- 在世界坐标 (x, z) 附近 radius 内找指定 prefab（服务端用信号把坐标传过来时用）
function T.FindEntityAt(prefab, x, z, radius)
    local best, bestd
    for _, e in ipairs(TheSim:FindEntities(x, 0, z, radius or 0.6, nil, { "INLIMBO" })) do
        if e.prefab == prefab then
            local ex, _, ez = e.Transform:GetWorldPosition()
            local d = (ex - x) ^ 2 + (ez - z) ^ 2
            if best == nil or d < bestd then best, bestd = e, d end
        end
    end
    return best
end

function T.OpenCrafting(recipe_name)
    ThePlayer.HUD:OpenCrafting()
    if recipe_name ~= nil then
        local menu = ThePlayer.HUD.controls.craftingmenu
        local ok, err = pcall(menu.PopulateRecipeDetailPanel, menu, recipe_name)
        if not ok then T.Log("PopulateRecipeDetailPanel 失败: " .. tostring(err)) end
    end
end

function T.CloseCrafting() ThePlayer.HUD:CloseCrafting(true) end

-- 拉近镜头（截物品/动画细节用）；distance 默认 12，原版约 30
function T.FocusCamera(distance)
    TheCamera:SetDistance(distance or 12)
    TheCamera:Snap()
end

-- 截图：等 settle 秒让画面稳定 → 发 SHOT（外部按窗口截图）→ 再等 hold 秒 → 调 fn
-- opts.target = 实体：额外裁出以它为中心的区域（中心取离地 opts.height 世界单位处，默认 1）；
-- opts.widget = 控件；opts.half = 裁剪半宽像素（默认 160）
function T.Shot(name, opts, fn)
    opts = opts or {}
    TheWorld:DoTaskInTime(opts.settle or 0.5, function()
        local sw, sh = TheSim:GetScreenSize()
        local data = { name = tostring(name), screen = { w = sw, h = sh } }
        local half = opts.half or 160
        local ok, err = pcall(function()
            if opts.target ~= nil and opts.target:IsValid() then
                local tx, _, tz = opts.target.Transform:GetWorldPosition()
                local x, y = TheSim:GetScreenPos(tx, opts.height or 1, tz)
                data.crop = { cx = x, cy = sh - y, half = half }
            elseif opts.widget ~= nil then
                local p = opts.widget:GetWorldPosition()
                data.crop = { cx = p.x, cy = sh - p.y, half = half }
            end
        end)
        if not ok then T.Log("Shot 裁剪位置计算失败: " .. tostring(err)) end
        emit("SHOT", data)
        if fn ~= nil then T.After(opts.hold or 1.2, fn) end
    end)
end

AddSimPostInit(function()
    TheWorld:ListenForEvent("playeractivated", function(world, player)
        if player ~= ThePlayer or T.started then return end
        T.started = true
        emit("READY", { dedicated = false, prefab = player.prefab })
        if HAS_CLIENT then
            TheWorld:DoTaskInTime(START_DELAY, function()
                emit("START", {})
                guarded(modimport, "scripts/altwf_client.lua")
            end)
        end
    end)
end)
