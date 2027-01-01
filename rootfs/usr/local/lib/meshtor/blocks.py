"""Open an offline Minetest Game world without touching existing Luanti settings."""
import os
from pathlib import Path
import sys


def defaults(software, cpus):
    # Keep the simulation and terrain workers from monopolizing small guests.
    # These are first-launch values. The game's own settings remain editable.
    return {
        "fps_max": 120, "fps_max_unfocused": 10,
        "screen_w": 960, "screen_h": 540,
        "vsync": "false", "default_game": "minetest",
        "creative_mode": "true", "enable_damage": "false",
        "server_announce": "false", "bind_address": "127.0.0.1",
        "enable_remote_media_server": "false", "update_information_url": "",
        "enable_client_modding": "false", "serverlist_url": "",
        "mesh_generation_threads": max(1, min(2, cpus//2)),
        "num_emerge_threads": 1, "client_mapblock_limit": 2600,
        "client_unload_unused_data_timeout": 45, "max_block_send_distance": 8,
        "viewing_range": 60 if software else 112, "mg_name": "v7",
        "smooth_lighting": "true", "enable_3d_clouds": "true",
        "mip_map": "true", "trilinear_filter": "true",
        "enable_waving_water": "true", "enable_waving_leaves": "true",
        "enable_waving_plants": "true", "enable_particles": "true",
        "enable_dynamic_shadows": "false" if software else "true",
        "shadow_map_texture_size": 1024, "shadow_map_max_distance": 64,
        "antialiasing": "none" if software else "fxaa",
    }


def command(home, software, cpus):
    root = home / ".local/share/meshtor/luanti"
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    config = root / "minetest.conf"
    try:
        with config.open("x", encoding="utf-8") as out:
            for k, v in defaults(software, cpus).items():
                print(k, "=", v, file=out)
    except FileExistsError:
        pass
    # --go requires an existing world with an explicit game ID on Luanti 5.10.
    world = root / "Highlands"
    world.mkdir(mode=0o700, exist_ok=True)
    try:
        with (world / "world.mt").open("x", encoding="utf-8") as out:
            print("gameid = minetest", "world_name = Highlands", "creative_mode = true",
                  "enable_damage = false", "backend = sqlite3", "player_backend = sqlite3",
                  "auth_backend = sqlite3", "mod_storage_backend = sqlite3", sep="\n", file=out)
    except FileExistsError:
        pass
    return ["/usr/games/luanti", "--config", str(config), "--world", str(world),
            "--gameid", "minetest", "--logfile", "", "--go"]


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import rendering
    forced = rendering.software()
    software = forced or os.getenv("MESHTOR_ACCELERATED") == "0"
    if forced:
        os.environ["LIBGL_ALWAYS_SOFTWARE"] = "1"
    if software:
        os.environ.setdefault("LP_NUM_THREADS", str(max(1, min(4, (os.cpu_count() or 2)//2))))
    args = command(Path.home(), software, os.cpu_count() or 1)
    os.execv(args[0], args)
