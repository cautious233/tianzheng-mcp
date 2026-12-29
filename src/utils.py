"""Small desktop actions restricted to the already verified T20 session."""
import re

from t20_openings import evaluate, wait_for_idle


def set_current_layer(doc, name, color=7):
    if (not name.strip() or name.strip() != name or len(name) > 255
            or re.search(r'[<>/\\":;?*|,=\x00-\x1f]', name)
            or type(color) is not int or not 1 <= color <= 255):
        raise ValueError("Supply a valid layer name and an ACI colour from 1 to 255.")
    if doc.ReadOnly or doc.GetVariable("TILEMODE") != 1:
        raise RuntimeError("Open a writable model-space drawing.")
    previous = doc.ActiveLayer
    layer = next((item for item in doc.Layers if item.Name.casefold() == name.casefold()), None)
    created = layer is None
    if not created and (layer.Freeze or layer.Lock or not layer.LayerOn):
        raise ValueError("The requested layer is locked, frozen or off.")
    old = None if created else layer.color
    doc.StartUndoMark()
    try:
        if created:
            layer = doc.Layers.Add(name)
        layer.color = color
        doc.ActiveLayer = layer
        if doc.ActiveLayer.ObjectID != layer.ObjectID or layer.color != color:
            raise RuntimeError("Layer or colour did not round-trip.")
        return {"success":True, "created":created, "name":layer.Name, "color":layer.color}
    except Exception as failure:
        if layer is not None:
            try:
                doc.ActiveLayer = previous
                if created:
                    layer.Delete()
                else:
                    layer.color = old
            except Exception as restore:
                raise RuntimeError("Layer recovery unverified. Inspect the active drawing: "
                                   + str(restore)) from failure
        raise
    finally:
        doc.EndUndoMark()


def simple_tool(app, doc, name, args):
    if int(app.ActiveDocument.HWND) != int(doc.HWND):
        raise RuntimeError("The active document changed.")
    if name == "layer_create":
        return set_current_layer(doc, args["name"], args.get("color", 7))
    if name == "zoom_extents":
        app.ZoomExtents()
        wait_for_idle(doc)
        return {"success":True, "message":"缩放到全图"}
    if name == "eval_lisp":
        # Explicitly trusted, arbitrary Lisp. Never use a shared result file.
        code = args["code"]
        if "\x00" in code or "\r" in code or "\n" in code:
            raise ValueError("Use a single-line expression or a typed tool.")
        return {"success":True, "result":evaluate(doc, "(progn " + code + ")")}
    raise ValueError("Unknown tool: " + name)
