"""GUI check: Blender survives the event loop after a sketch gets geometry.

``gui_smoke.py`` runs every step before the window's event loop starts, so
nothing deferred ever fires: timers, depsgraph handlers on later updates,
preview jobs. This drives the same edits from timers instead, the way a user
adds a line and a constraint, then leaves the loop running for a while.

Prints IDLE OK and exits 0 when Blender is still alive at the end; a crash
leaves no IDLE OK line and a non-zero exit code.
"""

import importlib
import sys
import traceback

import bpy

TARGET = "bl_ext.user_default.CAD_Sketcher"
IDLE_SECONDS = 20.0


def _enable_addon():
    import addon_utils

    for module in addon_utils.modules():
        if module.__name__.endswith(".CAD_Sketcher") and module.__name__ != TARGET:
            try:
                addon_utils.disable(module.__name__)
            except Exception:
                pass
    addon_utils.enable(TARGET, default_set=True)


def _view3d_context():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type != "VIEW_3D":
                continue
            for region in area.regions:
                if region.type == "WINDOW":
                    return {
                        "window": window,
                        "area": area,
                        "region": region,
                        "space_data": area.spaces.active,
                        "region_data": area.spaces.active.region_3d,
                    }
    return None


def _module(name):
    return importlib.import_module(f"{TARGET}.{name}")


_state = {}


def _fail():
    traceback.print_exc()
    print("IDLE FAILED", file=sys.stderr, flush=True)
    bpy.ops.wm.quit_blender()


def _step_sketch():
    """Enter a sketch on the origin XY plane, as the user did first."""
    try:
        with bpy.context.temp_override(**_view3d_context()):
            context = bpy.context
            _module("utilities.workplane").ensure_origin_workplane_empties(context)
            sketch = _module("operators.add_sketch").build_sketch_on_workplane(
                context, context.scene.sketcher.wp_xy
            )
            _module("model.sketch_ref").set_active_sketch(context, sketch.target_object)
            _state["sketch"] = sketch
        print("IDLE step: sketch", flush=True)
        bpy.app.timers.register(_step_first_line, first_interval=1.0)
    except Exception:
        _fail()


def _add_line(a, b):
    curve_ref = _module("model.curve_ref")
    sketch = _state["sketch"]
    p1 = curve_ref.PointRef.create(sketch, a)
    p2 = curve_ref.PointRef.create(sketch, b)
    return curve_ref.LineRef.create(sketch, p1, p2), p1, p2


def _solve():
    with bpy.context.temp_override(**_view3d_context()):
        _module("curve_solver").solve_system(bpy.context, sketch=_state["sketch"])
        _module("utilities.curve_data").refresh_curve_geometry(_state["sketch"])
        bpy.ops.ed.undo_push(message="edit")


def _step_first_line():
    try:
        _state["line1"], _, _state["end1"] = _add_line((0.0, 0.0), (2.0, 0.0))
        _solve()
        print("IDLE step: first line", flush=True)
        bpy.app.timers.register(_step_second_line, first_interval=1.0)
    except Exception:
        _fail()


def _step_second_line():
    try:
        line2, start2, _ = _add_line((2.0, 0.1), (2.0, 2.0))
        sc = _state["sketch"].constraints
        sc.add_coincident(
            curve_id_1=_state["end1"].curve_id, curve_id_2=start2.curve_id
        )
        sc.add_horizontal(curve_id_1=_state["line1"].curve_id)
        sc.add_vertical(curve_id_1=line2.curve_id)
        _solve()
        print("IDLE step: second line and constraints", flush=True)
        _state["left"] = IDLE_SECONDS
        bpy.app.timers.register(_step_idle, first_interval=0.5)
    except Exception:
        _fail()


def _step_idle():
    """Keep the loop drawing until the time is up, then quit cleanly."""
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            area.tag_redraw()
    _state["left"] -= 0.5
    if _state["left"] > 0:
        return 0.5
    print("IDLE OK", flush=True)
    bpy.ops.wm.quit_blender()
    return None


_enable_addon()
bpy.app.timers.register(_step_sketch, first_interval=1.0)
