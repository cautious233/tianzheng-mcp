"""Typed references between steps. Only verified CAD handles may cross a step."""
import re

# No templates, JSON paths, object attributes, text or drawing names are interpolated.
SOURCES = {
    "axis_create": ("axis_handles", {"number_axes", "axis_update", "sync_axes"}),
    "create_custom_axis_grid": ("axes", {"number_axes"}),
    "create_parking_spaces": ("outlines", {"number_parking_spaces"}),
    "wall_create": ("handles", {"set_wall_width"}),
    "wall_create_rect": ("handles", {"set_wall_width"}),
    "stair_create": ("handle", {"stair_display"}),
    "door_insert": ("handle", {"refresh_opening_width"}),
    "window_insert": ("handle", {"refresh_opening_width"}),
}
MANY = {"number_axes", "sync_axes", "number_parking_spaces"}


def _axis_count(tool, args):
    if tool == "axis_create":
        return len(args["bays"]) + len(args["depths"]) + 2
    if tool == "create_custom_axis_grid":
        return len(args["x_spacings"]) + len(args["y_spacings"]) + 2
    return None


def materialize(step, previous, completed=None):
    """Preflight with dummy handles, then revalidate real results before use."""
    args = dict(step["args"])
    if "source" not in step:
        return args
    reference = step["source"]
    n = reference["step"]
    if not 1 <= n <= len(previous):
        raise ValueError("source.step must identify an earlier step, starting at 1.")
    source = previous[n - 1]
    tool = step["tool"]
    field, consumers = SOURCES.get(source["tool"], (None, ()))
    if tool not in consumers or "handle" in args or "handles" in args:
        raise ValueError("Incompatible handle source or explicit handles supplied with source.")
    if source["tool"] == "stair_create" and source["args"].get("type") != 2:
        raise ValueError("stair_display needs an entire three-flight stair.")
    indices = reference.get("indices")
    count = _axis_count(source["tool"], source["args"])
    if field == "handle":
        count = 1
    if completed is None:
        # Some object counts (e.g. native bay rows) are only known after creation.
        size = count or (max(indices) + 1 if indices else 1)
        handles = [format(i + 1, "X") for i in range(size)]
    else:
        value = completed[n-1]["result"].get(field)
        if field == "axes":
            handles = [r.get("handle") for r in value or [] if r.get("ok")]
        else:
            handles = [value] if field == "handle" else value
        if (not isinstance(handles, list) or not handles or (count is not None and len(handles) != count)
                or any(not isinstance(h, str) or not re.fullmatch("[0-9a-fA-F]{1,16}", h)
                       or not int(h, 16) for h in handles)):
            raise ValueError("Source did not return all required handles.")
    if indices is not None:
        if max(indices) >= len(handles):
            raise ValueError("Selected index exceeds source handle count.")
        handles = [handles[i] for i in indices]
    if len({int(h, 16) for h in handles}) != len(handles):
        raise ValueError("Source returned duplicate handles.")
    if tool in MANY:
        if tool == "number_axes" and "labels" in args and len(args["labels"]) != len(handles):
            raise ValueError("Provide one label per selected axis.")
        args["handles"] = handles
    elif (count is None and indices is None) or len(handles) != 1:
        raise ValueError("Choose exactly one source index for a single-object edit.")
    else:
        args["handle"] = handles[0]
    return args


def summarize(results):
    # Keep handles, warnings and counts for follow-up edits, omit verbose per-label
    # geometry. Failure detail is always returned in full by the caller.
    summary = []
    for step in results:
        row = step["result"]
        keep = {k: v for k, v in row.items() if k in {
            "success", "entity_type", "handle", "handles", "axis_handles", "outlines",
            "wall_handle", "count", "entity_count", "created_count", "delta", "linked",
            "plan_symbol", "door_style", "model_symbol", "door_model", "mark",
            "warnings", "warning", "display_warning", "partial", "errors"}}
        if step["tool"] == "create_custom_axis_grid":
            keep["axis_handles"] = [x["handle"] for x in row["axes"] if x.get("ok")]
        if "labels" in row:
            keep["label_count"] = len(row["labels"])
        summary.append({"tool":step["tool"], "result":keep})
    return summary
