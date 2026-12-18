"""Natural three-light preset from the lighting workflow, for Surface inspection only."""
from copy import deepcopy
from surface_workflow.jobs import require

PRESETS = {
    'natural': [
        {'id': 'key', 'role': 'key', 'type': 'AREA', 'location': [-1.5, -2, 2], 'energy': 500, 'color': [1, .94, .85], 'size': 2},
        {'id': 'fill', 'role': 'fill', 'type': 'AREA', 'location': [2, -1, 1], 'energy': 160, 'color': [.82, .9, 1], 'size': 2},
        {'id': 'rim', 'role': 'rim', 'type': 'AREA', 'location': [1, 1.5, 2], 'energy': 350, 'color': [1, 1, 1], 'shape': 'RECTANGLE', 'size': .8, 'size_y': 2}],
}


def lights(name):
    require(name == "natural", "Only the natural inspection preset is supported", "UNSUPPORTED")
    return deepcopy(PRESETS[name])
