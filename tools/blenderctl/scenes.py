"""Closed subset of the scene workflow used by surface_workflow.inspection.rig."""
import math

import bpy
from surface_workflow.jobs import require


def find(collection, name):
    matches = [item for item in collection if item.name == name]
    require(len(matches) == 1, "Expected exactly one local ID: " + name)
    item = matches[0]
    require(not item.id_data.library and not item.id_data.override_library, "Linked or overridden ID: " + name)
    return item


def fresh(collection, name):
    require(not any(item.name.casefold() == name.casefold() for item in collection),
            "Name collision: " + name, "CONFLICT")


def create_object(op):
    require(set(op) == {"name", "kind", "collection"} and op["collection"] == "Surface Inspection"
            and op["kind"] in {"CAMERA", "LIGHT"}, "Unsupported inspection object")
    collection = find(bpy.data.collections, op["collection"])
    name = op["name"]
    fresh(bpy.data.objects, name)
    if op["kind"] == "CAMERA":
        fresh(bpy.data.cameras, name + ".Camera")
        data = bpy.data.cameras.new(name + ".Camera")
    else:
        fresh(bpy.data.lights, name + ".Light")
        data = bpy.data.lights.new(name + ".Light", "AREA")
    item = bpy.data.objects.new(name, data)
    require(item.name == name, "Blender changed requested object name")
    collection.objects.link(item)


def configure_data(op):
    item = find(bpy.data.objects, op["object"])
    data = item.data
    require(op["data_scope"] == "single_user" and data.users == 1 and not data.library
            and not data.override_library and not data.animation_data, "Need private, local static data")
    if op["op"] == "camera.configure":
        require(item.type == "CAMERA" and 0 < op["clip_start"] < op["clip_end"], "Invalid camera range")
        fields = ("clip_start", "clip_end")
    else:
        require(op["op"] == "light.configure" and item.type == "LIGHT" and data.type == "AREA",
                "Only inspection area lights are supported")
        fields = ("size", "color", "energy")
    require(set(op) == {"op", "object", "data_scope", *fields}, "Unsupported data properties")
    for name in fields:
        value = op[name]
        setattr(data, name, value)
        actual = getattr(data, name)
        values = zip(value, actual, strict=True) if name == "color" else [(value, actual)]
        require(all(math.isclose(a, b, rel_tol=1e-5, abs_tol=1e-6) for a, b in values),
                "Blender clamped " + name)


def execute(op):
    name = op["name"]
    require(name == "Surface Inspection", "Expected the dedicated inspection rig")
    if op["op"] == "collection.create":
        require(set(op) == {"op", "name", "parent"} and set(op["parent"]) == {"scene"},
                "Only scene-root inspection collections are supported")
        parent = find(bpy.data.scenes, op["parent"]["scene"]).collection
        fresh(bpy.data.collections, name)
        collection = bpy.data.collections.new(name)
        require(collection.name == name, "Blender changed collection name")
        parent.children.link(collection)
    else:
        require(op["op"] == "world.create" and set(op) == {"op", "name", "scene", "color", "strength"}
                and op["color"] == [.115, .125, .14] and op["strength"] == 1, "Unsupported inspection world")
        scene = find(bpy.data.scenes, op["scene"])
        fresh(bpy.data.worlds, name)
        world = bpy.data.worlds.new(name)
        require(world.name == name, "Blender changed world name")
        world.use_nodes = True
        node = world.node_tree.nodes["Background"]
        node.inputs["Color"].default_value = (*op["color"], 1)
        node.inputs["Strength"].default_value = op["strength"]
        scene.world = world
    bpy.context.view_layer.update()
