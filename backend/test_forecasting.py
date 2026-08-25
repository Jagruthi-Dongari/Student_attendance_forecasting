import os

import numpy as np
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    precision_score,
    r2_score,
    recall_score,
)
from statsmodels.tsa.arima.model import ARIMA

try:
    from backend.preprocessing import load_daywise_attendance, student_histories
except ModuleNotFoundError:
    from preprocessing import load_daywise_attendance, student_histories


DATA_PATH = os.getenv(
    "DAYWISE_DATA_PATH",
    os.path.join(
        os.path.dirname(__file__),
        "data",
        "student_attendance_daywise_500_students_135_days.xlsx",
    ),
)

ARIMA_ORDER = (2, 0, 2)
TEST_DAYS = 27
CLASSIFICATION_THRESHOLD = 0.5


def forecast_arima(history, horizon=1, order=ARIMA_ORDER):
    history = np.asarray(history, dtype=float)
    history = history[np.isfinite(history)]

    if len(history) == 0:
        return np.zeros(horizon)

    if np.all(history == history[0]):
        return np.full(horizon, history[0])

    try:
        model = ARIMA(
            history,
            order=order,
            enforce_stationarity=False,
            enforce_invertibility=False,
        )

        fitted_model = model.fit()

        forecast = np.asarray(
            fitted_model.forecast(steps=horizon),
            dtype=float,
        )

        return np.clip(forecast, 0, 1)

    except Exception:
        return np.full(horizon, np.mean(history))


def main():
    print("=" * 70)
    print("        STUDENT ATTENDANCE ARIMA MODEL TESTING")
    print("=" * 70)

    print("\nLoading dataset...")

    df, day_columns = load_daywise_attendance(DATA_PATH)

    print(f"Dataset shape : {df.shape}")
    print(f"Day columns   : {len(day_columns)}")

    all_actual = []
    all_predictions = []
    students_tested = 0

    for history in student_histories(df, day_columns):

        if len(history) <= TEST_DAYS:
            continue

        train_data = history[:-TEST_DAYS]
        test_data = history[-TEST_DAYS:]

        predictions = forecast_arima(
            train_data,
            horizon=TEST_DAYS,
            order=ARIMA_ORDER,
        )

        min_length = min(
            len(test_data),
            len(predictions),
        )

        all_actual.extend(
            test_data[:min_length]
        )

        all_predictions.extend(
            predictions[:min_length]
        )

        students_tested += 1

    y_true = np.asarray(all_actual)
    y_pred = np.asarray(all_predictions)

    if len(y_true) == 0:
        raise ValueError(
            "No students had enough data for evaluation."
        )

    # -------------------------------------------------
    # REGRESSION METRICS
    # -------------------------------------------------

    mse = mean_squared_error(
        y_true,
        y_pred,
    )

    mae = mean_absolute_error(
        y_true,
        y_pred,
    )

    rmse = np.sqrt(mse)

    r2 = r2_score(
        y_true,
        y_pred,
    )

    non_zero = y_true != 0

    mape = (
        np.mean(
            np.abs(
                (
                    y_true[non_zero]
                    - y_pred[non_zero]
                )
                / y_true[non_zero]
            )
        )
        * 100
        if np.any(non_zero)
        else 0
    )

    # -------------------------------------------------
    # CLASSIFICATION METRICS
    # -------------------------------------------------

    y_true_class = (
        y_true >= CLASSIFICATION_THRESHOLD
    ).astype(int)

    y_pred_class = (
        y_pred >= CLASSIFICATION_THRESHOLD
    ).astype(int)

    accuracy = (
        accuracy_score(
            y_true_class,
            y_pred_class,
        )
        * 100
    )

    precision = (
        precision_score(
            y_true_class,
            y_pred_class,
            zero_division=0,
        )
        * 100
    )

    recall = (
        recall_score(
            y_true_class,
            y_pred_class,
            zero_division=0,
        )
        * 100
    )

    f1 = (
        f1_score(
            y_true_class,
            y_pred_class,
            zero_division=0,
        )
        * 100
    )

    # -------------------------------------------------
    # CONFUSION MATRIX
    # -------------------------------------------------

    tn, fp, fn, tp = confusion_matrix(
        y_true_class,
        y_pred_class,
        labels=[0, 1],
    ).ravel()

    # -------------------------------------------------
    # DISPLAY RESULTS
    # -------------------------------------------------

    print("\n")
    print("=" * 70)
    print("                 MODEL EVALUATION RESULTS")
    print("=" * 70)

    print(f"\nStudents tested        : {students_tested}")
    print(f"Total test predictions : {len(y_true)}")

    print("\n--- Regression Metrics ---")

    print(f"MSE                   : {mse:.4f}")
    print(f"MAE                   : {mae:.4f}")
    print(f"RMSE                  : {rmse:.4f}")
    print(f"R² Score              : {r2:.4f}")
    print(f"MAPE / Error          : {mape:.2f}%")

    print("\n--- Classification Metrics ---")

    print(f"Accuracy              : {accuracy:.2f}%")
    print(f"Precision             : {precision:.2f}%")
    print(f"Recall                : {recall:.2f}%")
    print(f"F1 Score              : {f1:.2f}%")

    print("\n--- Confusion Matrix ---")

    print(f"True Negatives (TN)   : {tn}")
    print(f"False Positives (FP)  : {fp}")
    print(f"False Negatives (FN)  : {fn}")
    print(f"True Positives (TP)   : {tp}")

    print("\n")
    print("=" * 70)
    print("                 TESTING COMPLETED")
    print("=" * 70)


if __name__ == "__main__":
    main()