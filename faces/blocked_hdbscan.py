"""HDBSCAN for face vectors, with the distances computed in blocks.

``hdbscan`` with ``algorithm='best'`` compares high-dimensional points one pair at a
time, in one thread: hours for a library of 150,000 faces. This module builds the
same tree, edge by edge in the same order, and leaves the rest (tree labelling,
cluster selection) to the package, so the labels are the package's.

The order of the edges decides the labels wherever distances are equal, which is
common: the distance used is the largest of the pair's distance and both faces'
core distances. So nothing here may be approximate. A float32 matrix product only
rules pairs out, with a margin above its largest possible rounding error; every
pair it cannot rule out is measured by the package's own float64 function.
"""

import logging
import time

import numpy as np

logger = logging.getLogger("facet.face_cluster")

# Faces whose comparisons are computed ahead in one matrix product while the tree grows.
AHEAD = 64
# Most vectors converted to float64 at once for the exact distances.
EXACT_ROWS = 4096
PROGRESS_SECONDS = 30


def cluster_labels(points, min_cluster_size, min_samples, epsilon):
    """The labels of ``hdbscan.HDBSCAN(algorithm='best', metric='euclidean')``.

    Args:
        points: C-contiguous float32 matrix, one vector of length 1 (or 0) per row,
            more than 60 columns (below that the package picks another algorithm).
        min_cluster_size, min_samples, epsilon: as in ``hdbscan.HDBSCAN``, with
            ``epsilon`` its ``cluster_selection_epsilon``.

    Returns:
        One label per row, -1 for a row without a cluster.
    """
    from hdbscan._hdbscan_linkage import label
    from hdbscan.hdbscan_ import _tree_to_labels

    if min_cluster_size < 2 or min_samples < 1:
        raise ValueError("min_cluster_size must be at least 2 and min_samples at least 1")
    finite = np.isfinite(points).all(axis=1)
    if not finite.all():  # the package leaves such rows out and gives them no cluster
        labels = np.full(len(points), -1)
        labels[finite] = cluster_labels(points[finite], min_cluster_size, min_samples, epsilon)
        return labels

    edges = _spanning_tree(points, _core_distances(points, min(min_samples, len(points) - 1)))
    # Not a stable sort, so the call must stay the package's own, on the same layout.
    edges = edges[np.argsort(edges.T[2]), :]
    return _tree_to_labels(points, label(edges), min_cluster_size, cluster_selection_epsilon=epsilon)[0]


def _half_squares_and_margin(points):
    """Half the squared length of each row, and the margin for comparing float32 products.

    For a fixed ``x``, ``x.y - |y|^2/2`` (here: nearness) orders all ``y`` by their
    distance to ``x``: it is ``(|x|^2 - distance^2) / 2``. In float32 the product is off
    by at most ``columns * 2^-24 * |x| * |y|``, whatever the order of its sum; the margin
    is twice that, plus room for the few single roundings around it.
    """
    half = np.einsum('ij,ij->i', points, points, dtype=np.float64) / 2
    margin = (2 * points.shape[1] + 8) * 2.0 ** -24 * max(2 * half.max(), np.finfo(np.float32).tiny)
    return half, margin


def _exact_distances(metric, point, points, rows):
    """``metric``'s own float64 distances from ``point`` to the given rows of ``points``."""
    return np.concatenate([
        metric.pairwise(point[None].astype(np.float64), points[rows[i:i + EXACT_ROWS]].astype(np.float64))[0]
        for i in range(0, len(rows), EXACT_ROWS)])


def _progress(what, total):
    """A function that logs how much of ``total`` is done, at most every ``PROGRESS_SECONDS``."""
    last = time.monotonic()

    def report(done):
        nonlocal last
        now = time.monotonic()
        if now - last >= PROGRESS_SECONDS:
            last = now
            logger.info("  %s: %d%%", what, 100 * done // total)

    return report


def _core_distances(points, min_samples):
    """Distance from each row to its ``min_samples``-th nearest other row."""
    from sklearn.metrics import DistanceMetric  # the package measures these with scikit-learn's

    metric = DistanceMetric.get_metric('euclidean')
    n, columns = points.shape
    k = min_samples + 1  # each row finds itself too, at distance 0
    half, margin = _half_squares_and_margin(points)
    half = half.astype(np.float32)
    core = np.empty(n)
    report = _progress("Core distances", n)
    step = max(1, columns // 8)  # `scratch` and the partition below take at most a quarter of `points`
    scratch = np.empty((step, n), np.float32)
    for start in range(0, n, step):
        report(start)
        block = points[start:start + step]
        nearness = np.matmul(block, points.T, out=scratch[:len(block)])
        nearness -= half
        kth = np.partition(nearness, n - k, axis=1)[:, n - k].copy()  # a view would keep the partition
        for i, floor in enumerate(kth - np.float32(2 * margin)):
            rows = np.flatnonzero(nearness[i] >= floor)
            core[start + i] = np.partition(_exact_distances(metric, block[i], points, rows), k - 1)[k - 1]
    return core


def _spanning_tree(points, core):
    """Edges ``(tree face, new face, distance)`` of the package's spanning tree, in its order.

    Prim's algorithm from row 0: each step measures the newest face against all faces
    outside the tree and adds the closest one. Of equal distances the lowest row wins,
    and a face keeps the first tree face that reached its distance.
    """
    from hdbscan.dist_metrics import DistanceMetric

    metric = DistanceMetric.get_metric('euclidean')
    n = len(points)
    half, margin = _half_squares_and_margin(points)
    edges = np.empty((n - 1, 3))
    distance = np.full(n, np.inf)  # to the tree; stays inf for the faces in it
    source = np.zeros(n, np.intp)  # the tree face at that distance
    outside = np.ones(n, bool)
    # The faces that can still come closer to the tree: outside it, and farther from it
    # than their own core distance. A tree face below `floor` in nearness cannot do it.
    ids, vectors = np.arange(n), points
    floor = np.full(n, -np.inf, np.float32)
    position = np.arange(n)  # of a face in `ids`, -1 when it is not there
    ahead = {}  # face -> its row of `nearness`
    report = _progress("Grouping faces", n)
    face = 0
    for i in range(n - 1):
        outside[face] = False
        distance[face] = np.inf
        if position[face] >= 0:
            floor[position[face]] = np.inf
        if face not in ahead:
            report(i)
            keep = np.flatnonzero(floor < np.inf)
            if len(keep) <= 0.75 * len(ids):
                position[ids] = -1
                ids, vectors, floor = ids[keep], vectors[keep], floor[keep]
                position[ids] = np.arange(len(ids))
            # The faces closest to the tree are the likely next ones.
            likely = np.argpartition(distance, min(AHEAD, n) - 1)[:AHEAD - 1]
            batch = np.concatenate([[face], likely[outside[likely]]])
            ahead = {int(f): row for row, f in enumerate(batch)}
            nearness = points[batch] @ vectors.T
            nearness -= half[batch, None].astype(np.float32)
        rows = np.flatnonzero(nearness[ahead[face]] >= floor)
        rows = rows[distance[ids[rows]] > core[face]]
        if len(rows):
            found = ids[rows]
            new = _exact_distances(metric, points[face], vectors, rows)
            new = np.maximum(np.maximum(new, core[found]), core[face])
            closer = new < distance[found]
            rows, found, new = rows[closer], found[closer], new[closer]
            distance[found] = new
            source[found] = face
            floor[rows] = np.where(new > core[found], half[found] - new * new / 2 - margin, np.inf)
        face = int(distance.argmin())
        edges[i] = source[face], face, distance[face]
    return edges
