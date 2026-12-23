"""Evidence image renderer showing aligned ORB keypoints side-by-side."""

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .matching import ImageFeatures


def render_evidence_image(
    query: ImageFeatures,
    ref: ImageFeatures,
    bank_name: str,
    inlier_matches: list[cv2.DMatch],
    total_inliers: int,
    max_matches: int = 80,
) -> Image.Image:
    """Draw a side-by-side comparison PNG with geometrically aligned keypoints."""
    matches_to_draw = inlier_matches[:max_matches]

    if matches_to_draw:
        canvas = cv2.drawMatches(
            query.rgb_array,
            query.keypoints,
            ref.rgb_array,
            ref.keypoints,
            matches_to_draw,
            None,
            matchColor=(46, 204, 113),
            singlePointColor=(149, 165, 166),
            flags=cv2.DrawMatchesFlags_NOT_DRAW_SINGLE_POINTS,
        )
    else:
        h = max(query.rgb_array.shape[0], ref.rgb_array.shape[0])
        w_q = query.rgb_array.shape[1]
        w_r = ref.rgb_array.shape[1]
        canvas = np.full((h, w_q + w_r, 3), 245, dtype=np.uint8)
        canvas[: query.rgb_array.shape[0], :w_q] = query.rgb_array
        canvas[: ref.rgb_array.shape[0], w_q : w_q + w_r] = ref.rgb_array

    body = Image.fromarray(canvas)
    banner_height = 46
    out = Image.new("RGB", (body.width, body.height + banner_height), (24, 32, 48))
    out.paste(body, (0, banner_height))

    draw = ImageDraw.Draw(out)
    font = ImageFont.load_default(size=20)
    left_label = "Uploaded Screenshot"
    shown = len(matches_to_draw)
    right_label = f"Closest Reference: {bank_name} ({total_inliers} aligned points, showing {shown})"
    split_x = query.rgb_array.shape[1]

    draw.text((16, 12), left_label, font=font, fill=(255, 255, 255))
    draw.text((split_x + 16, 12), right_label, font=font, fill=(130, 224, 170))
    return out
