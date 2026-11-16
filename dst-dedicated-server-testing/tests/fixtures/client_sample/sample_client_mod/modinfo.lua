name = "altwf client-only sample"
description = "Client-only fixture for dst_client_run.py. Never publish."
author = "alt_workflow"
version = "1"
api_version = 10
dst_compatible = true
all_clients_require_mod = false
client_only_mod = true

configuration_options =
{
    { name = "badge_text", label = "Badge text", options = { { description = "OK", data = "CLIENT MOD OK" }, { description = "Alt", data = "CLIENT MOD ALT" } }, default = "CLIENT MOD OK" },
}
