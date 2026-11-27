"""
InterEKT-inspired iterative transect centerline extraction.

Adapts the InterEKT tool's "Méthode d'Olivier" approach for binary masks:
- Automatic base detection via temporal mask overlap
- Iterative transect tracking from base to tip
- Contour intersection instead of intensity profiling
"""

from pathlib import Path
from typing import List, Optional, Tuple

import cv2
import numpy as np
from scipy.stats import circmean as scipy_circmean

from skeletonize_plus import (
    _distribute_points,
    _find_endpoints_with_skeleton,
    _find_mask_centroid,
    _fit_rectangle_to_points,
    _get_contour_intercept_with_rectangle_axis,
    _get_endpoint_neighborhood_adaptive,
    _line_segment_intersect_contour,
    _validate_and_clean_centerline,
    _calculate_adaptive_parameters,
)


def _circmean_angles(angles: np.ndarray) -> float:
    """Compute circular mean of angles in radians."""
    if len(angles) == 0:
        return 0.0
    return float(scipy_circmean(angles, high=np.pi, low=-np.pi))


def _get_overlap_centroid(mask_paths: List[str], rep_mask: np.ndarray) -> np.ndarray:
    """
    Build temporal overlap map and return centroid of the most stable region.

    Args:
        mask_paths: All frame mask paths.
        rep_mask: Representative frame mask (for shape reference).

    Returns:
        Overlap centroid as (x, y) array.
    """
    overlap_map = np.zeros(rep_mask.shape, dtype=np.float64)
    for path in mask_paths:
        frame = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if frame is None:
            continue
        _, mask = cv2.threshold(frame, 128, 255, cv2.THRESH_BINARY)
        overlap_map += (mask > 0).astype(np.float64)

    max_overlap = overlap_map.max()
    if max_overlap == 0:
        raise ValueError("No overlap found across frames")

    # Threshold at 90% of max to isolate the most stable (base) region
    for pct in [0.9, 0.8, 0.7, 0.5, 0.3]:
        threshold = max_overlap * pct
        stable_region = (overlap_map >= threshold).astype(np.uint8) * 255
        if np.sum(stable_region) > 0:
            break
    else:
        raise ValueError("No stable overlap region found")

    moments = cv2.moments(stable_region)
    if moments["m00"] == 0:
        raise ValueError("Could not compute overlap centroid")
    return np.array([moments["m10"] / moments["m00"], moments["m01"] / moments["m00"]])


def find_base_and_initialize(
    mask_paths: List[str],
    edge_percentage: Optional[float] = None,
) -> Tuple[np.ndarray, float, float, np.ndarray]:
    """
    Find the base edge point and compute initial tracking parameters.

    Does the full skeletonize_plus edge detection on both endpoints, builds a
    rough centerline between them, then picks the base as the endpoint whose
    edge point is closer to the overlap centroid *along the centerline*.

    Returns the base edge point's cross-section center, the perpendicular
    tracking angle, the initial diameter, and the representative mask.

    For single-frame: falls back to bottom-most skeleton endpoint.

    Args:
        mask_paths: List of mask image paths for one object across frames.
        edge_percentage: Contour neighborhood percentage. None = auto.

    Returns:
        (base_center, initial_angle, initial_diameter, rep_mask)
    """
    if not mask_paths:
        raise ValueError("No mask paths provided")

    # Load representative frame
    rep_idx = len(mask_paths) // 2
    rep_frame = cv2.imread(str(mask_paths[rep_idx]), cv2.IMREAD_GRAYSCALE)
    _, rep_mask = cv2.threshold(rep_frame, 128, 255, cv2.THRESH_BINARY)

    # Find contour and skeleton endpoints
    contours, _ = cv2.findContours(
        rep_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )
    if not contours:
        raise ValueError("No contours in representative mask")
    largest = max(contours, key=cv2.contourArea)
    contour_pts = largest.reshape(-1, 2).astype(np.float64)

    # Redistribute contour points uniformly
    x_u, y_u = _distribute_points(contour_pts[:, 0], contour_pts[:, 1], len(contour_pts))
    uniform_contour = np.column_stack((x_u, y_u))

    # Auto-calculate edge_percentage if needed
    if edge_percentage is None:
        edge_percentage, _ = _calculate_adaptive_parameters(largest, rep_mask)

    # Find skeleton endpoints
    ep1, ep2, _ = _find_endpoints_with_skeleton(rep_mask)
    if ep1 is None or ep2 is None:
        raise ValueError("Could not find skeleton endpoints")

    # Do the full skeletonize_plus edge detection for both endpoints:
    # neighborhood → rectangle → contour intercept
    start_neighborhood = _get_endpoint_neighborhood_adaptive(
        ep1, uniform_contour, edge_percentage
    )
    end_neighborhood = _get_endpoint_neighborhood_adaptive(
        ep2, uniform_contour, edge_percentage
    )
    start_rect = _fit_rectangle_to_points(start_neighborhood)
    end_rect = _fit_rectangle_to_points(end_neighborhood)
    start_edge = _get_contour_intercept_with_rectangle_axis(
        start_rect, ep1, uniform_contour
    )
    end_edge = _get_contour_intercept_with_rectangle_axis(
        end_rect, ep2, uniform_contour
    )

    # Build a rough centerline between the two edge points (same as skeletonize_plus)
    edge_segments = []
    axis_intersections = [start_edge, end_edge]
    for corner_idx in range(len(axis_intersections)):
        start_corner = axis_intersections[corner_idx]
        end_corner = axis_intersections[(corner_idx + 1) % len(axis_intersections)]
        start_idx = np.argmin(np.sum((uniform_contour - start_corner) ** 2, axis=1))
        end_idx = np.argmin(np.sum((uniform_contour - end_corner) ** 2, axis=1))
        if start_idx <= end_idx:
            segment = uniform_contour[start_idx: end_idx + 1]
        else:
            segment = np.vstack([uniform_contour[start_idx:], uniform_contour[: end_idx + 1]])
        if len(segment) > 1:
            n_sample = max(50, len(segment))
            x_seg, y_seg = _distribute_points(segment[:, 0], segment[:, 1], n_sample)
            seg = np.column_stack((x_seg, y_seg))
            if corner_idx == 1:
                seg = seg[::-1]
            edge_segments.append(seg)

    if len(edge_segments) < 2:
        raise ValueError("Could not build rough centerline")

    rough_centerline = (edge_segments[0] + edge_segments[1]) / 2

    # Choose base: which edge point is closer to overlap centroid along centerline?
    if len(mask_paths) == 1:
        # Single frame: use bottom-most endpoint as base
        if ep1[1] > ep2[1]:
            base_ep, base_edge, base_rect = ep1, start_edge, start_rect
        else:
            base_ep, base_edge, base_rect = ep2, end_edge, end_rect
    else:
        overlap_centroid = _get_overlap_centroid(mask_paths, rep_mask)

        # Compute cumulative arc length along rough centerline
        diffs = np.diff(rough_centerline, axis=0)
        seg_lengths = np.linalg.norm(diffs, axis=1)
        arc_length = np.concatenate([[0], np.cumsum(seg_lengths)])

        # Project overlap centroid onto centerline (find nearest point)
        dists_to_overlap = np.linalg.norm(rough_centerline - overlap_centroid, axis=1)
        overlap_arc = arc_length[np.argmin(dists_to_overlap)]

        # Project both edge points onto centerline
        dists_start = np.linalg.norm(rough_centerline - start_edge, axis=1)
        dists_end = np.linalg.norm(rough_centerline - end_edge, axis=1)
        start_arc = arc_length[np.argmin(dists_start)]
        end_arc = arc_length[np.argmin(dists_end)]

        # Pick the edge point closer along the centerline to overlap centroid
        if abs(start_arc - overlap_arc) <= abs(end_arc - overlap_arc):
            base_ep, base_edge, base_rect = ep1, start_edge, start_rect
        else:
            base_ep, base_edge, base_rect = ep2, end_edge, end_rect

    # Use the rough centerline to determine initial angle and base_center.
    # The base edge point is at one end of the rough centerline.
    dists_to_start = np.linalg.norm(rough_centerline - base_edge, axis=1)
    base_cl_idx = np.argmin(dists_to_start)

    # Base center is the rough centerline point nearest to the base edge
    base_center = rough_centerline[base_cl_idx].copy()

    # Initial angle: tangent of rough centerline at the base, pointing inward
    # Use a few points from the base end to compute tangent direction
    if base_cl_idx < len(rough_centerline) // 2:
        # Base is at the start of centerline — direction goes forward
        look_end = min(base_cl_idx + 5, len(rough_centerline) - 1)
        tangent = rough_centerline[look_end] - rough_centerline[base_cl_idx]
    else:
        # Base is at the end of centerline — direction goes backward
        look_start = max(base_cl_idx - 5, 0)
        tangent = rough_centerline[look_start] - rough_centerline[base_cl_idx]

    initial_angle = float(np.arctan2(-tangent[1], tangent[0]))

    # Initial diameter: compute a perpendicular transect at the base center
    perp_x = np.sin(initial_angle)
    perp_y = np.cos(initial_angle)
    RR = 50.0  # generous search radius
    t_start = base_center - RR * np.array([perp_x, perp_y])
    t_end = base_center + RR * np.array([perp_x, perp_y])
    intersections = _line_segment_intersect_contour(t_start, t_end, uniform_contour)

    if len(intersections) >= 2:
        # Pick the pair that best straddles base_center
        best_pair = None
        best_dist = float("inf")
        for i in range(len(intersections)):
            for j in range(i + 1, len(intersections)):
                mid = (intersections[i] + intersections[j]) / 2
                d = np.linalg.norm(mid - base_center)
                if d < best_dist:
                    best_dist = d
                    best_pair = (intersections[i], intersections[j])
        initial_diameter = float(np.linalg.norm(best_pair[0] - best_pair[1]))
    else:
        # Fallback: estimate from mask area / centerline length
        total_arc = np.sum(np.linalg.norm(np.diff(rough_centerline, axis=0), axis=1))
        mask_area = np.sum(rep_mask > 0)
        initial_diameter = mask_area / max(total_arc, 1.0)

    return base_center, initial_angle, initial_diameter, rep_mask


def _get_transect_contour_intersections(
    transect_start: np.ndarray,
    transect_end: np.ndarray,
    contour_points: np.ndarray,
    projected_center: np.ndarray,
) -> Optional[Tuple[np.ndarray, np.ndarray]]:
    """
    Find the best edge pair where a transect line crosses the contour.

    Picks the pair of intersections that best straddles the projected center.
    """
    intersections = _line_segment_intersect_contour(
        transect_start, transect_end, contour_points
    )

    if len(intersections) < 2:
        return None

    if len(intersections) == 2:
        return intersections[0], intersections[1]

    # More than 2 intersections: pick the pair that best straddles projected_center
    best_pair = None
    best_score = float("inf")

    for i in range(len(intersections)):
        for j in range(i + 1, len(intersections)):
            midpoint = (intersections[i] + intersections[j]) / 2
            dist_to_center = np.linalg.norm(midpoint - projected_center)
            if dist_to_center < best_score:
                best_score = dist_to_center
                best_pair = (intersections[i], intersections[j])

    return best_pair


def interekt_track_single_frame(
    mask_path: str,
    base_center: np.ndarray,
    initial_angle: float,
    initial_diameter: float,
    step: float = 0.3,
    percent_diam: float = 1.4,
    n_points: Optional[int] = None,
    edge_percentage: Optional[float] = None,
) -> np.ndarray:
    """
    Iterative transect tracking for a single frame.

    Starting from base_center, steps forward along the mask, finding
    contour intersections on perpendicular transects at each step.
    """
    # Load mask and contour
    frame = cv2.imread(str(mask_path), cv2.IMREAD_GRAYSCALE)
    if frame is None:
        raise ValueError(f"Could not read mask: {mask_path}")
    _, mask = cv2.threshold(frame, 128, 255, cv2.THRESH_BINARY)

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        raise ValueError(f"No contours found in mask: {mask_path}")
    largest_contour = max(contours, key=cv2.contourArea)
    contour_points = largest_contour.reshape(-1, 2).astype(np.float64)

    # Redistribute contour points uniformly
    x_u, y_u = _distribute_points(contour_points[:, 0], contour_points[:, 1], len(contour_points))
    contour_points = np.column_stack((x_u, y_u))

    # Auto-calculate parameters if needed
    if n_points is None or edge_percentage is None:
        auto_edge, auto_n = _calculate_adaptive_parameters(largest_contour, mask)
        if n_points is None:
            n_points = auto_n
        if edge_percentage is None:
            edge_percentage = auto_edge

    # Snap base_center to this frame's mask if it falls outside
    theta = initial_angle
    xc, yc = base_center[0], base_center[1]
    bx, by = int(round(xc)), int(round(yc))
    if (
        bx < 0 or bx >= mask.shape[1] or
        by < 0 or by >= mask.shape[0] or
        mask[by, bx] == 0
    ):
        mask_ys, mask_xs = np.where(mask > 0)
        if len(mask_xs) == 0:
            raise ValueError(f"Empty mask: {mask_path}")
        dists = (mask_xs - xc) ** 2 + (mask_ys - yc) ** 2
        nearest_idx = np.argmin(dists)
        xc, yc = float(mask_xs[nearest_idx]), float(mask_ys[nearest_idx])

    current_diameter = initial_diameter

    # Tracking state
    centerline_points = [np.array([xc, yc])]
    diameters = [current_diameter]
    angles = [theta]

    # Buffer size for angle smoothing
    angle_buffer_size = 5
    max_iterations = 2000

    for iteration in range(max_iterations):
        # Mean of recent diameters for step calculation
        recent_diams = diameters[-min(len(diameters), 5):]
        mean_diam = np.mean(recent_diams)

        # Actual step size
        step_size = step * mean_diam

        # Project the transect forward
        RR = percent_diam * mean_diam

        # Projected center (one step forward from current center)
        # theta uses standard math convention: arctan2(-dy, dx)
        # Forward direction in image coords: (cos(theta), -sin(theta))
        x_proj = xc + step_size * np.cos(theta)
        y_proj = yc - step_size * np.sin(theta)

        # Transect endpoints perpendicular to forward direction
        # Perpendicular to (cos(theta), -sin(theta)) is (sin(theta), cos(theta))
        x1 = x_proj - RR * np.sin(theta)
        y1 = y_proj - RR * np.cos(theta)
        x2 = x_proj + RR * np.sin(theta)
        y2 = y_proj + RR * np.cos(theta)

        transect_start = np.array([x1, y1])
        transect_end = np.array([x2, y2])
        projected_center = np.array([x_proj, y_proj])

        # Find contour intersections
        result = _get_transect_contour_intersections(
            transect_start, transect_end, contour_points, projected_center
        )

        if result is None:
            break

        edge1, edge2 = result

        # New centerline point and diameter
        new_center = (edge1 + edge2) / 2
        new_diameter = float(np.linalg.norm(edge1 - edge2))

        # Diameter filter: reject if >50% deviation
        # Skip on first iteration since initial_diameter from rectangle fitting
        # can overestimate; first real measurement calibrates
        if iteration > 0 and (new_diameter < 0.5 * mean_diam or new_diameter > 1.5 * mean_diam):
            break

        # Check that new center is inside the mask
        nx, ny = int(round(new_center[0])), int(round(new_center[1]))
        if (
            nx < 0
            or nx >= mask.shape[1]
            or ny < 0
            or ny >= mask.shape[0]
            or mask[ny, nx] == 0
        ):
            break

        # Update tracking state
        centerline_points.append(new_center)
        diameters.append(new_diameter)
        xc, yc = new_center[0], new_center[1]

        # Compute local angle from edge orientation
        local_angle = float(np.arctan2(-(edge2[1] - edge1[1]), edge2[0] - edge1[0]))

        # Smooth angle using circular mean of recent angles + derivative angle
        recent_pts = np.array(centerline_points[-min(len(centerline_points), angle_buffer_size):])
        if len(recent_pts) >= 2:
            diffs_x = np.diff(recent_pts[:, 0])
            diffs_y = np.diff(recent_pts[:, 1])
            derivative_angles = np.arctan2(-diffs_y, diffs_x)
            derivative_angle = _circmean_angles(derivative_angles)

            recent_angles = np.array(angles[-min(len(angles), angle_buffer_size):])
            all_angles = np.append(recent_angles, derivative_angle)
            theta = _circmean_angles(all_angles)
        else:
            theta = local_angle

        angles.append(theta)

    if len(centerline_points) < 2:
        raise ValueError("Tracking produced fewer than 2 centerline points")

    # Convert to numpy array
    centerline = np.array(centerline_points)

    # Validate and redistribute
    centerline = _validate_and_clean_centerline(centerline, mask, n_points)

    return centerline


def interekt_centerline(
    mask_dir: str,
    n_points: Optional[int] = None,
    edge_percentage: Optional[float] = None,
    step: float = 0.3,
    percent_diam: float = 1.4,
) -> List[np.ndarray]:
    """
    Process all frames in a mask directory using InterEKT tracking.

    Performs shared base detection across all frames, then tracks each frame
    independently from the detected base.

    Args:
        mask_dir: Path to directory containing mask .bmp files for one object.
        n_points: Number of output centerline points. None = auto.
        edge_percentage: Edge percentage parameter. None = auto.
        step: Step multiplier for tracking.
        percent_diam: Transect width as multiple of diameter.

    Returns:
        List of centerline arrays, one per frame, each shape (n_points, 2).
    """
    mask_dir = Path(mask_dir)
    mask_paths = sorted(mask_dir.glob("*.bmp"))
    if not mask_paths:
        raise ValueError(f"No mask files found in {mask_dir}")

    # Step 1: Find base and compute initial tracking params
    base_center, initial_angle, initial_diameter, rep_mask = find_base_and_initialize(
        [str(p) for p in mask_paths],
        edge_percentage=edge_percentage,
    )

    # Step 2: Track each frame
    centerlines = []
    for mask_path in mask_paths:
        try:
            centerline = interekt_track_single_frame(
                str(mask_path),
                base_center,
                initial_angle,
                initial_diameter,
                step=step,
                percent_diam=percent_diam,
                n_points=n_points,
                edge_percentage=edge_percentage,
            )
            centerlines.append(centerline)
        except Exception as e:
            print(f"Warning: InterEKT tracking failed for {mask_path}: {e}")
            centerlines.append(np.zeros((0, 2)))

    return centerlines
