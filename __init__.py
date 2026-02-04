
bl_info = {
    "name": "PSD Output",
    "author": "Johnny Matthews",
    "version": (1, 0, 0),
    "blender": (5, 0, 0),
    "location": "Render Properties > PSD Output",
    "description": "Export render layers as PSD files",
    "category": "Render",
}

import bpy
import os
import subprocess
import tempfile
import re
from pathlib import Path
from bpy.app.handlers import persistent


class PSDOutputSettings(bpy.types.PropertyGroup):
    """Settings for PSD output extension"""
    
    enabled: bpy.props.BoolProperty(
        name="Enable PSD Output",
        description="Automatically create PSD file after rendering",
        default=True
    )  # type: ignore
    
    cleanup_temp_files: bpy.props.BoolProperty(
        name="Cleanup Temporary Files",
        description="Delete temporary PNG files after PSD creation",
        default=True
    ) # type: ignore
    
    reverse_layer_order: bpy.props.BoolProperty(
        name="Reverse Layer Order",
        description="Reverse the order of layers in the PSD file",
        default=True
    ) # type: ignore

def expand_blender_path_template(path, scene, frame=None):
    """
    Expand Blender path templates in a path string.
    
    Handles:
    - // : Blend file directory (relative path)
    - # : Frame number (each # is a digit, zero-filled)
    - Scene name placeholders
    
    Args:
        path: Path string potentially containing Blender templates
        scene: Blender scene object
        frame: Frame number (uses current frame if not specified)
    
    Returns:
        Expanded absolute path string
    """
    if not path:
        return path
    
    if frame is None:
        frame = scene.frame_current
    
    # Expand // (relative to blend file directory)
    if path.startswith("//"):
        blend_dir = os.path.dirname(bpy.path.abspath(bpy.data.filepath)) if bpy.data.filepath else ""
        path = os.path.join(blend_dir, path[2:])
    
    # Expand # notation for frame numbers
    # Find the LAST sequence of # symbols to determine zero-fill width
    hash_matches = list(re.finditer(r'#+', path))
    if hash_matches:
        last_match = hash_matches[-1]
        hash_count = len(last_match.group())
        frame_str = str(frame).zfill(hash_count)
        # Replace only the last occurrence
        path = path[:last_match.start()] + frame_str + path[last_match.end():]
    
    # Make absolute if not already
    path = bpy.path.abspath(path)
    
    return path


def construct_output_filepath(directory, file_name, slot_name, frame, scene):
    """
    Construct the full output filepath from File Output node components.
    
    Expands Blender path templates in each component and combines them.
    
    Args:
        directory: Base directory (can contain Blender templates like //)
        file_name: Base filename (can contain Blender templates like # for frames)
        slot_name: Slot/layer name suffix (can contain Blender templates)
        frame: Frame number
        scene: Blender scene object
    
    Returns:
        Tuple of (expanded_directory, expanded_filename_with_frame)
    """
    # Expand templates in each component
    expanded_dir = expand_blender_path_template(directory, scene, frame)
    expanded_file_name = expand_blender_path_template(file_name, scene, frame)
    expanded_slot_name = expand_blender_path_template(slot_name, scene, frame)
    
    # Ensure directory is absolute
    if not os.path.isabs(expanded_dir):
        expanded_dir = os.path.abspath(expanded_dir)
    
    # Combine file name and slot name
    full_filename = f"{expanded_file_name}{expanded_slot_name}"
    
    return expanded_dir, full_filename


class RENDER_PT_psd_output(bpy.types.Panel):
    """Panel for PSD Output settings"""
    bl_label = "PSD Output"
    bl_idname = "RENDER_PT_psd_output"
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = "render"
    bl_options = {'DEFAULT_CLOSED'}
    
    def draw_header(self, context):
        layout = self.layout
        settings = context.scene.psd_output_settings
        layout.prop(settings, "enabled", text="")
    
    def draw(self, context):
        layout = self.layout
        settings = context.scene.psd_output_settings
        
        layout.enabled = settings.enabled
        
        layout.prop(settings, "cleanup_temp_files")
        layout.prop(settings, "reverse_layer_order")
        
        box = layout.box()
        box.label(text="Requirements:", icon='INFO')
        box.label(text="• ImageMagick must be installed")
        box.label(text="• File Output nodes in Compositor")
        box.label(text="• Output format: PNG")


def get_file_output_nodes(scene):
    """Get all File Output nodes from the compositor (Blender 5.0+)
    
    Searches through the main compositor and any nested node groups.
    """
    print(f"PSD Output: Checking for compositor nodes...")
    
    # In Blender 5.0+, compositor nodes are accessed via scene.compositing_node_group
    if not hasattr(scene, 'compositing_node_group') or scene.compositing_node_group is None:
        print(f"PSD Output: No compositing_node_group found")
        return []
    
    output_nodes = []
    
    def search_node_tree(node_tree, depth=0):
        """Recursively search node tree for File Output nodes"""
        indent = "  " * depth
        print(f"PSD Output:{indent}Searching node tree: {node_tree.name}")
        
        # Print all nodes found
        print(f"PSD Output:{indent}Total nodes: {len(node_tree.nodes)}")
        for i, node in enumerate(node_tree.nodes):
            print(f"PSD Output:{indent}  Node {i}: {node.name} (type: {node.type})")
        
        # Look for File Output nodes
        for node in node_tree.nodes:
            if node.type == 'OUTPUT_FILE':
                output_nodes.append(node)
                print(f"PSD Output:{indent}Found File Output node: {node.name}")
            # Recursively search node groups
            elif node.type == 'GROUP' and hasattr(node, 'node_tree') and node.node_tree:
                print(f"PSD Output:{indent}Found Group node: {node.name}, searching inside...")
                search_node_tree(node.node_tree, depth + 1)
    
    node_tree = scene.compositing_node_group
    print(f"PSD Output: Found compositing_node_group: {node_tree}")
    
    search_node_tree(node_tree)
    
    print(f"PSD Output: Total File Output nodes found: {len(output_nodes)}")
    return output_nodes


def get_output_path_and_frame(scene):
    """Get the output path and current frame for naming"""
    render = scene.render
    frame = scene.frame_current
    
    # Get the base output path
    output_path = bpy.path.abspath(render.filepath)
    
    # If output path is empty, use the blend file location
    if not output_path:
        if bpy.data.filepath:
            output_path = os.path.dirname(bpy.path.abspath(bpy.data.filepath))
        else:
            output_path = tempfile.gettempdir()
    
    return output_path, frame


def collect_rendered_layers(scene, frame):
    """Collect all rendered layer PNG files from File Output nodes"""
    output_nodes = get_file_output_nodes(scene)
    
    if not output_nodes:
        print("PSD Output: No File Output nodes found in compositor")
        return []
    
    layer_files = []
    
    for node in output_nodes:
        print(f"PSD Output: Processing File Output node: {node.name}")
        
        # In Blender 5.0+, the attribute is 'directory' instead of 'base_path'
        base_dir = node.directory
        print(f"PSD Output: Base directory template: {base_dir}")
        
        # Get the base file name from the node
        file_name = node.file_name if hasattr(node, 'file_name') else ""
        print(f"PSD Output: Base file name template: {file_name}")
        
        # In Blender 5.0+, file_slots is now file_output_items
        for slot in node.file_output_items:
            # In Blender 5.0+, path is now name
            slot_name = slot.name if slot.name else "Render"
            
            # Construct the output filepath, expanding Blender templates
            expanded_dir, full_filename = construct_output_filepath(
                base_dir, file_name, slot_name, frame, scene
            )
            
            print(f"PSD Output: Expanded directory: {expanded_dir}")
            print(f"PSD Output: Expanded filename: {full_filename}")
            
            # Construct the expected filename with frame number
            # Blender File Output adds frame padding automatically, check both variants
            frame_str = str(frame).zfill(4)
            
            # Try multiple naming variations that Blender might use
            filename_variants = [
                f"{full_filename}.png",  # No frame number
                f"{full_filename}_{frame_str}.png",  # Underscore separated
                f"{full_filename}{frame_str}.png",  # Direct concatenation
            ]
            
            filepath = None
            for variant in filename_variants:
                test_path = os.path.join(expanded_dir, variant)
                if os.path.exists(test_path):
                    filepath = test_path
                    print(f"PSD Output: Found layer '{slot_name}' at {filepath}")
                    break
            
            if filepath:
                layer_files.append({
                    'name': slot_name,
                    'path': filepath
                })
            else:
                print(f"PSD Output: Warning - Expected file not found for '{slot_name}'")
                print(f"PSD Output:   Checked variants in {expanded_dir}:")
                for variant in filename_variants:
                    print(f"PSD Output:     - {variant}")
    
    return layer_files


def create_psd_with_imagemagick(layer_files, output_path, reverse_order=True):
    """Use ImageMagick to create a PSD file from PNG layers"""
    
    if not layer_files:
        print("PSD Output: No layer files to process")
        return False
    
    # Build ImageMagick command based on working batch file pattern
    cmd = ["magick"]
    
    # Process layers in the order they should appear
    layers_to_process = layer_files
    
    for layer in layers_to_process:
        # Each layer is wrapped in parentheses with proper settings
        # Pattern: ( -page +0+0 -label "Name" file[0] -background none -mosaic -set colorspace RGB )
        cmd.extend([
            "(",
            "-page", "+0+0",
            "-label", layer['name'],
            f"{layer['path']}[0]",  # [0] reads just the first image
            "-background", "none",
            "-mosaic",
            "-set", "colorspace", "RGB",
            ")"
        ])
    
    # Clone all layers, mosaic them, and reverse
    # Pattern: ( -clone 0--1 -background none -mosaic ) -reverse output.psd
    cmd.extend([
        "(",
        "-clone", "0--1",
        "-background", "none",
        "-mosaic",
        ")"
    ])
    
    if reverse_order:
        cmd.append("-reverse")
    
    
    # Output file
    cmd.append(output_path)
    
    try:
        print(f"PSD Output: Running ImageMagick command...")
        print(f"PSD Output: Command: {' '.join(cmd)}")
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        print(f"PSD Output: Successfully created {output_path}")
        return True
    except subprocess.CalledProcessError as e:
        print(f"PSD Output: Error running ImageMagick: {e}")
        print(f"PSD Output: stderr: {e.stderr}")
        return False
    except FileNotFoundError:
        print("PSD Output: Error - ImageMagick not found. Please install ImageMagick and ensure 'magick' is in your PATH")
        return False


@persistent
def render_complete_handler(scene):
    """Handler called when render completes"""
    settings = scene.psd_output_settings
    
    if not settings.enabled:
        return
    
    print("PSD Output: Render complete, processing layers...")
    
    # Get output path and frame
    output_base, frame = get_output_path_and_frame(scene)
    
    # Collect rendered layers from File Output nodes
    layer_files = collect_rendered_layers(scene, frame)
    
    if not layer_files:
        print("PSD Output: No layers found to export")
        return
    
    # Construct PSD output filename
    # Format: filename_framenumber.psd
    if bpy.data.filepath:
        blend_name = Path(bpy.data.filepath).stem
    else:
        blend_name = "untitled"
    
    psd_filename = f"{blend_name}_{frame:04d}.psd"
    psd_path = os.path.join(os.path.dirname(output_base) if os.path.isfile(output_base) else output_base, psd_filename)
    
    # Create PSD using ImageMagick
    success = create_psd_with_imagemagick(
        layer_files,
        psd_path,
        reverse_order=settings.reverse_layer_order
    )
    
    if success and settings.cleanup_temp_files:
        # Note: We don't delete the PNG files as they're the primary output from Blender
        # User might want them for other purposes
        print("PSD Output: Cleanup skipped - preserving source PNG files")


# Registration
classes = (
    PSDOutputSettings,
    RENDER_PT_psd_output,
)


def register():
    """Register extension classes and handlers"""
    for cls in classes:
        bpy.utils.register_class(cls)
    
    bpy.types.Scene.psd_output_settings = bpy.props.PointerProperty(type=PSDOutputSettings)
    
    # Register render complete handler
    if render_complete_handler not in bpy.app.handlers.render_complete:
        bpy.app.handlers.render_complete.append(render_complete_handler)
    
    print("PSD Output extension registered")


def unregister():
    """Unregister extension classes and handlers"""
    # Remove render complete handler
    if render_complete_handler in bpy.app.handlers.render_complete:
        bpy.app.handlers.render_complete.remove(render_complete_handler)
    
    del bpy.types.Scene.psd_output_settings
    
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    
    print("PSD Output extension unregistered")


if __name__ == "__main__":
    register()
