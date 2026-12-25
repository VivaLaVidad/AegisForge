"""Start a GUI PIE session for the player. No gameplay state is modified."""
import unreal

_handle = None
def start_pie(delta):
    global _handle
    subsystem = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if subsystem.is_in_play_in_editor():
        return
    subsystem.editor_request_begin_play()
    unreal.unregister_slate_post_tick_callback(_handle)
_handle = unreal.register_slate_post_tick_callback(start_pie)
