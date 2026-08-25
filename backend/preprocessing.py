"""Preprocessing helpers for day-wise attendance datasets."""

from pathlib import Path

import pandas as pd


EXPECTED_DAY_COUNT = 135


def load_daywise_attendance(data_path, expected_day_count=EXPECTED_DAY_COUNT):
    """Load and validate a day-wise attendance workbook.

    Attendance values are returned as binary floats. Missing values remain
    missing so they are not mistaken for absences.
    """
    frame = pd.read_excel(Path(data_path))
    frame.columns = [str(column).strip().lower() for column in frame.columns]

    day_columns = [f"day{day}" for day in range(1, expected_day_count + 1)]
    missing_columns = [column for column in day_columns if column not in frame.columns]
    if missing_columns:
        raise ValueError(
            "Missing required day columns: " + ", ".join(missing_columns)
        )

    source_values = frame[day_columns]
    attendance_values = source_values.apply(pd.to_numeric, errors="coerce")
    nonnumeric_mask = source_values.notna() & attendance_values.isna()
    if nonnumeric_mask.any().any():
        invalid_values = source_values.where(nonnumeric_mask).stack().unique()
        raise ValueError(
            "Attendance values must be numeric 0 or 1; found: "
            + ", ".join(str(value) for value in invalid_values[:10])
        )

    invalid_mask = attendance_values.notna() & ~attendance_values.isin([0, 1])
    if invalid_mask.any().any():
        invalid_values = attendance_values.where(invalid_mask).stack().unique()
        raise ValueError(
            "Attendance values must be 0 or 1; found: "
            + ", ".join(str(value) for value in invalid_values[:10])
        )

    frame[day_columns] = attendance_values.astype("Float64")
    return frame, day_columns


def student_histories(frame, day_columns):
    """Return non-missing attendance histories without changing day order."""
    histories = []
    for _, row in frame.iterrows():
        history = row[day_columns].dropna().astype(float).to_numpy()
        histories.append(history)
    return histories
