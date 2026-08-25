"""Attendance forecasting model utilities.

This module contains the ARIMA model and its safe fallback calculation.  It is
kept separate from the Flask routes so the forecasting logic can be reused and
tested independently.
"""

import warnings

import numpy as np
from statsmodels.tsa.arima.model import ARIMA


ARIMA_ORDER = (2, 0, 2)
FORECAST_DAYS = 27
MIN_ARIMA_DAYS = 108


def forecast_uses_model(daily_count):
    """Return whether there is enough history to train the ARIMA model."""
    return daily_count >= MIN_ARIMA_DAYS


def forecast_from_daily(daily_attendance, last_day, horizon=FORECAST_DAYS):
    """Forecast attendance from 0/1 daily attendance values.

    Uses ARIMA when enough varied history exists; otherwise, returns the
    average of the most recent 27 days as a stable fallback.
    """
    history = np.asarray(daily_attendance, dtype=float)
    if history.size == 0:
        return []

    fallback = float(np.mean(history[-min(27, len(history)):]))
    values = np.full(horizon, fallback)
    used_model = False
    if forecast_uses_model(len(history)) and np.unique(history).size > 1:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                fitted = ARIMA(
                    history, order=ARIMA_ORDER,
                    enforce_stationarity=False, enforce_invertibility=False,
                ).fit()
                values = np.asarray(fitted.forecast(steps=horizon), dtype=float)
                used_model = True
        except (ValueError, np.linalg.LinAlgError):
            pass

    values = np.clip(values, 0, 1)
    return [
        {"day": int(last_day) + index + 1,
         "prediction": round(float(value) * 100, 2),
         "used_model": used_model}
        for index, value in enumerate(values)
    ]


def forecast_percentage(predictions, fallback=0):
    """Return the average percentage across forecasted days."""
    return (round(float(np.mean([item["prediction"] for item in predictions])), 2)
            if predictions else float(fallback))
