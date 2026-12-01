from pathlib import Path
import sys

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.phone_data import (
    EXPECTED_COLUMNS,
    load_phone_data,
    price_band_summary,
    price_rank_correlations,
    summarize_phone_data,
    validate_phone_data,
)

DATA_PATH = ROOT / "Telecom Dataset.csv"


def load_data():
    return pd.read_csv(DATA_PATH)


def test_csv_loads_with_expected_schema_and_shape():
    frame = load_phone_data(DATA_PATH)
    assert frame.shape == (50, 17)
    assert frame.columns.tolist() == EXPECTED_COLUMNS


def test_product_ids_are_unique_and_present():
    frame = load_data()
    assert frame["PID"].notna().all()
    assert frame["PID"].is_unique


def test_validation_rejects_ids_that_duplicate_after_trimming():
    frame = load_data()
    frame.loc[0, "PID"] = "  duplicate-id "
    frame.loc[1, "PID"] = "duplicate-id"
    with pytest.raises(ValueError, match="after trimming whitespace"):
        validate_phone_data(frame)


def test_binary_features_are_yes_no():
    frame = load_data()
    for column in ["Blue", "Wi_Fi", "Tch_Scr", "Ext_Mem"]:
        assert set(frame[column].str.lower()) <= {"yes", "no"}


def test_numeric_fields_are_finite_and_non_negative():
    frame = load_data()
    numeric = frame.drop(columns=["PID", "Blue", "Wi_Fi", "Tch_Scr", "Ext_Mem"])
    assert numeric.notna().all().all()
    assert (numeric >= 0).all().all()


def test_summary_covers_all_numeric_fields():
    summary = summarize_phone_data(load_data())
    assert summary.index.tolist() == [
        "Px_h", "Px_w", "Scr_h", "Scr_w", "PC", "FC", "Int_Mem",
        "Bty_Pwr", "RAM", "Depth", "Weight", "Price",
    ]
    assert summary["count"].eq(50).all()
    assert (summary["q1"] <= summary["q3"]).all()


def test_price_correlations_are_bounded_and_ranked():
    correlations = price_rank_correlations(load_data())
    assert "Price" not in correlations.index
    assert correlations.between(-1, 1).all()
    assert correlations.abs().is_monotonic_decreasing


def test_price_band_summary_covers_all_products_and_orders_bands():
    frame = load_data()
    original = frame.copy(deep=True)
    summary = price_band_summary(frame, bands=3)
    assert summary["product_count"].sum() == len(frame)
    assert summary["product_count"].gt(0).all()
    assert summary["mean_listed_price"].is_monotonic_increasing
    pd.testing.assert_frame_equal(frame, original)


def test_price_band_summary_rejects_invalid_band_count():
    with pytest.raises(ValueError, match="at least 2"):
        price_band_summary(load_data(), bands=1)


@pytest.mark.parametrize(
    ("column", "value", "message"),
    [
        ("PID", "", "must not be blank"),
        ("PID", "duplicate", "must be unique"),
        ("Blue", "unknown", "yes/no"),
        ("Price", "unknown", "non-numeric"),
        ("Price", float("inf"), "non-finite"),
        ("RAM", -1, "must be positive"),
        ("Price", 0, "must be positive"),
        ("Px_h", 0, "must be positive"),
    ],
)
def test_validation_rejects_invalid_values(column, value, message):
    frame = load_data()
    frame[column] = frame[column].astype(object)
    frame.loc[0, column] = value
    if column == "PID" and value == "duplicate":
        frame.loc[1, column] = "duplicate"
    with pytest.raises(ValueError, match=message):
        validate_phone_data(frame)


def test_validation_rejects_missing_values():
    frame = load_data()
    frame.loc[0, "Price"] = None
    with pytest.raises(ValueError, match="missing values"):
        validate_phone_data(frame)


def test_validation_rejects_wrong_column_order():
    frame = load_data()[list(reversed(EXPECTED_COLUMNS))]
    with pytest.raises(ValueError, match="columns in this order"):
        validate_phone_data(frame)


def test_analysis_does_not_mutate_input():
    frame = load_data()
    original = frame.copy(deep=True)
    summarize_phone_data(frame)
    price_rank_correlations(frame)
    price_band_summary(frame)
    pd.testing.assert_frame_equal(frame, original)


def test_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_phone_data(tmp_path / "missing.csv")


def test_price_correlations_skip_constant_predictors():
    frame = load_data()
    frame["Depth"] = 1
    correlations = price_rank_correlations(frame)
    assert "Depth" not in correlations.index
    assert correlations.notna().all()


def test_price_correlations_reject_constant_price():
    frame = load_data()
    frame["Price"] = 100
    with pytest.raises(ValueError, match="Price must vary"):
        validate_phone_data(frame)

SUPPLEMENTARY_DATA = ROOT / "data" / "raw" / "smartphones_india_cleaned.csv"


def test_supplementary_india_dataset_matches_provenance_record():
    frame = pd.read_csv(SUPPLEMENTARY_DATA)
    assert frame.shape == (758, 29)
    assert {"brand", "model", "price_inr", "ram_gb", "storage_gb", "has_5g"} <= set(frame.columns)
    assert frame["brand"].notna().all()
    assert frame["model"].notna().all()
    assert frame["brand"].astype(str).str.strip().ne("").all()
    assert frame["model"].astype(str).str.strip().ne("").all()
    for column in ["price_inr", "ram_gb", "storage_gb"]:
        values = pd.to_numeric(frame[column], errors="coerce")
        assert values.notna().all()
        assert values.gt(0).all()
    assert frame["has_5g"].dropna().astype(str).str.lower().isin(["true", "false"]).all()



def test_validation_rejects_duplicate_column_names():
    frame = load_data()
    frame.columns = list(frame.columns[:-1]) + ["RAM"]
    with pytest.raises(ValueError, match="duplicate column names"):
        validate_phone_data(frame)


def test_binary_values_are_case_and_whitespace_tolerant():
    frame = load_data()
    frame.loc[0, "Blue"] = " YES "
    assert validate_phone_data(frame) is frame


def test_loader_rejects_duplicate_raw_csv_headers(tmp_path):
    path = tmp_path / "duplicate_headers.csv"
    path.write_text(
        "PID,Blue, Wi_Fi ,Wi_Fi,Tch_Scr,Ext_Mem,Px_h,Px_w,Scr_h,Scr_w,PC,FC,Int_Mem,Bty_Pwr,RAM,Depth,Weight,Price\\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="duplicate column names after trimming"):
        load_phone_data(path)


def test_loader_rejects_blank_raw_csv_headers(tmp_path):
    path = tmp_path / "blank_header.csv"
    path.write_text(
        ",Blue,Wi_Fi,Tch_Scr,Ext_Mem,Px_h,Px_w,Scr_h,Scr_w,PC,FC,Int_Mem,Bty_Pwr,RAM,Depth,Weight,Price\\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="blank column names"):
        load_phone_data(path)


def test_loader_trims_whitespace_from_valid_csv_headers(tmp_path):
    frame = load_data()
    frame.columns = [f" {column} " for column in frame.columns]
    path = tmp_path / "whitespace_headers.csv"
    frame.to_csv(path, index=False)
    loaded = load_phone_data(path)
    assert loaded.columns.tolist() == EXPECTED_COLUMNS
    assert loaded.shape == (50, 17)
