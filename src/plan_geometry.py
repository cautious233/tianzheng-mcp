"""Pure WCS geometry for command-only MCP tools. All distances in mm."""
import math


def number(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("Expected a finite number.")
    return float(value)


def stations(origin, spans):
    out = [number(origin)]
    if not spans:
        raise ValueError("Supply at least one spacing in each direction.")
    for v in map(number, spans):
        if v <= 0:
            raise ValueError("Grid spacings must be positive.")
        out.append(number(out[-1] + v))
    return out


def column_request(name, args):
    """Expand column centers identically in offline preflight and on Windows."""
    dims = {k: number(args.get(k, default)) for k, default in
            (("width", 600), ("depth", 600), ("height", 3000))}
    rotation = number(args.get("rotation_deg", 0))
    if not all(1 <= v <= 1e7 for v in dims.values()) or abs(rotation) > 360:
        raise ValueError("Column dimensions must be 1–10000000 mm and rotation within ±360°.")
    if name == "column_create":
        xs, ys = [number(args["cx"])], [number(args["cy"])]
    elif name == "column_create_grid":
        if (len(args["bays"]) + 1) * (len(args["depths"]) + 1) > 256:
            raise ValueError("Split the grid into batches of at most 256 centers.")
        xs = stations(args.get("origin_x", 0), args["bays"])
        ys = stations(args.get("origin_y", 0), args["depths"])
    else:
        raise ValueError("Unknown column tool.")
    if any(abs(v) >= 1e12 for v in xs + ys):
        raise ValueError("Expected WCS coordinates smaller than 1e12 mm in magnitude.")
    if any(b - a <= 0.001 for seq in (xs, ys) for a, b in zip(seq, seq[1:])):
        raise ValueError("Duplicate column centers.")
    return dict(points=[[x, y] for x in xs for y in ys], rotation_deg=rotation, **dims)


def room_seeds(walls):
    """Find bounded components between orthogonal wall axes. T20 measures real faces."""
    walls = [tuple(round(x, 5) for x in w) for w in walls]
    xs = sorted({v for x, _, a, _ in walls for v in (x, a)})
    ys = sorted({v for _, y, _, b in walls for v in (y, b)})
    if not xs or len(xs)*len(ys)>200000:
        if not xs:
            return []
        raise ValueError("Large grid. Limit scope with wall_handles or use explicit interior points.")
    xs = [xs[0]-1, *xs, xs[-1]+1]
    ys = [ys[0]-1, *ys, ys[-1]+1]
    xi = {v:i for i,v in enumerate(xs)}
    yi = {v:i for i,v in enumerate(ys)}
    vertical, horizontal = set(), set()
    for x,y,a,b in walls:
        if x == a and y != b:
            vertical.update((xi[x], j) for j in range(yi[min(y,b)], yi[max(y,b)]))
        elif y == b and x != a:
            horizontal.update((i, yi[y]) for i in range(xi[min(x,a)], xi[max(x,a)]))
        else:
            raise ValueError("Automatic detection requires orthogonal walls. Supply interior points.")
    unseen = {(i,j) for i in range(len(xs)-1) for j in range(len(ys)-1)}
    seeds = []
    while unseen:
        stack = [unseen.pop()]
        outer = False
        best = None
        while stack:
            i,j = stack.pop()
            outer |= i in (0,len(xs)-2) or j in (0,len(ys)-2)
            dx,dy = xs[i+1]-xs[i],ys[j+1]-ys[j]
            choice = (min(dx,dy),dx*dy,(xs[i]+xs[i+1])/2,(ys[j]+ys[j+1])/2)
            if best is None or choice>best:
                best=choice
            for neighbor,blocked in (
                ((i-1,j),(i,j) in vertical),((i+1,j),(i+1,j) in vertical),
                ((i,j-1),(i,j) in horizontal),((i,j+1),(i,j+1) in horizontal)):
                if not blocked and neighbor in unseen:
                    stack.append(neighbor)
                    unseen.remove(neighbor)
        if not outer:
            seeds.append(best[2:])
    return sorted(seeds)


def section_transform(source, target, angle, direction):
    """Resolve a uniform scale, rotation and translation. Never reshape native DXF data."""
    if len(source)!=len(target) or len(target)<3:
        raise ValueError("Point count differs from the continuous section template.")
    first = complex(*source[0])
    origin = complex(*target[0])
    v = complex(*source[1])-first
    w = complex(*target[1])-origin
    if abs(v)<.001 or abs(w)<.001:
        raise ValueError("Degenerate first segment.")
    ratio = w/v
    for p,q in zip(source,target):
        if abs((complex(*p)-first)*ratio+origin-complex(*q))>.001:
            raise ValueError("Provide a similarly shaped continuous section template.")
    turn = math.atan2(ratio.imag,ratio.real)
    if not correct_side(target,angle+turn,direction):
        raise ValueError("Section faces the wrong side. Select an opposite-facing template.")
    return abs(ratio), turn


def correct_side(pts,angle,direction):
    x,y = pts[0]
    a,b = pts[1]
    nx,ny = y-b,a-x
    side = nx*(direction[0]-x)+ny*(direction[1]-y)
    return side*(nx*math.cos(angle)+ny*math.sin(angle))>0


def axis_positions(lines, side, offset, labels, start, letters):
    """Place centres beyond the outermost endpoint. Base template points north."""
    vertical = side in ("south","north")
    target = []
    for handle,a,b in lines:
        x,y = a[:2]
        u,v = b[:2]
        if abs(a[2])>.001 or abs(b[2])>.001 or math.dist(a,b)<.001:
            raise ValueError("Expected planar, nondegenerate axes at Z=0.")
        if vertical and abs(x-u)<.001:
            target.append((x,min(y,v)-offset if side=="south" else max(y,v)+offset,handle))
        elif not vertical and abs(y-v)<.001:
            target.append((min(x,u)-offset if side=="west" else max(x,u)+offset,y,handle))
        else:
            raise ValueError("All axes must be perpendicular to the requested side.")
    target.sort(key=lambda v:v[0 if vertical else 1])
    if len({round(t[0 if vertical else 1],4) for t in target})!=len(target):
        raise ValueError("Duplicate axis station.")
    if labels is None:
        labels = [str(i) if vertical else letters(i) for i in range(start,start+len(lines))]
    if len(labels)!=len(lines) or any(not s.strip() or '\n' in s or '\r' in s for s in labels):
        raise ValueError("Supply one nonempty single-line label per axis.")
    return [(h,(x,y),label) for (x,y,h),label in zip(target,labels)]
