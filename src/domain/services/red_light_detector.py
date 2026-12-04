# src/domain/services/red_light_detector.py

import numpy as np

from domain.entities.rgb8_frame import Rgb8Frame
from domain.value_objects.computed_values.red_bright_points_in_frame import RedBrightPointsInFrame


class RedLightDetector:
    """
    モノクロ画像の輝点列を行ごとの輝度ピークから検出する。
    """

    def execute(
        self,
        frame: Rgb8Frame,
    ) -> RedBrightPointsInFrame:
        """
        輝度合計が最大の30列から、行ごとの輝度ピークを検出する。

        Parameters
        ----------
        frame : Rgb8Frame
            モノクロ画像（HxW, uint8）を持つドメイン画像 ValueObject
        Returns
        -------
        RedBrightPointsInFrame
        """

        if frame is None or not isinstance(frame, Rgb8Frame):
            return RedBrightPointsInFrame.create(np.empty((0, 2), dtype=np.int32))

        gray = frame.data
        if gray is None or gray.ndim != 2 or gray.dtype != np.uint8 or gray.size == 0:
            return RedBrightPointsInFrame.create(np.empty((0, 2), dtype=np.int32))

        width = min(30, gray.shape[1])
        column_sums = gray.sum(axis=0, dtype=np.int64)
        window_sums = np.convolve(column_sums, np.ones(width, dtype=np.int64), mode="valid")
        x_start = int(np.argmax(window_sums))
        column = gray[:, x_start:x_start + width]
        row_sums = column.sum(axis=1, dtype=np.int64)

        points = []
        y = 0
        while y < len(row_sums):
            end = y
            while end + 1 < len(row_sums) and row_sums[end + 1] == row_sums[y]:
                end += 1
            if (row_sums[y] > 100
                    and (y > 0 or end < len(row_sums) - 1 or len(row_sums) == 1)
                    and (y == 0 or row_sums[y] > row_sums[y - 1])
                    and (end == len(row_sums) - 1 or row_sums[y] > row_sums[end + 1])):
                peak_y = (y + end) // 2
                brightest = np.flatnonzero(column[peak_y] == column[peak_y].max())
                peak_x = x_start + (int(brightest[0]) + int(brightest[-1])) // 2
                points.append((peak_x, peak_y))
            y = end + 1

        if len(points) == 0:
            return RedBrightPointsInFrame.create(np.empty((0, 2), dtype=np.int32))

        return RedBrightPointsInFrame.create(np.array(points, dtype=np.int32))
