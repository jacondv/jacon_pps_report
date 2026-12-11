"""Surface-area (BPA) parameters are user settings: persisted, editable in
the Settings dialog, and part of what a calculation result depends on."""

from pps.app.settings import AppSettings
from pps.core.surface_area import DEFAULT_AREA_PARAMS, AreaParams


def test_defaults_follow_the_radii():
    p = DEFAULT_AREA_PARAMS
    assert p.radii == (0.10, 0.15)
    assert p.voxel_size_m == min(p.radii) / 2
    assert p.outlier_radius_m == 2 * min(p.radii)
    assert p.normal_radius_m == 2 * max(p.radii)
    assert (p.outlier_nb_points, p.normal_max_nn, p.orient_k) == (8, 30, 50)


def test_area_params_round_trip(qtbot):
    store = AppSettings()
    assert store.area_params == DEFAULT_AREA_PARAMS

    custom = AreaParams(radius_min_m=0.05, radius_max_m=0.1, voxel_size_m=0.025, orient_k=20)
    store.apply_updates(**AppSettings.area_param_updates(custom))
    assert AppSettings().area_params == custom


def test_swapped_radii_are_put_in_order(qtbot):
    store = AppSettings()
    store.apply_updates(area_radius_min_m=0.3, area_radius_max_m=0.1)
    assert store.area_params.radii == (0.1, 0.3)


def test_settings_dialog_edits_area_params(qtbot):
    from pps.ui.dialogs.settings_dialog import SettingsDialog

    store = AppSettings()
    dialog = SettingsDialog(store)
    qtbot.addWidget(dialog)
    dialog.area_spins["radius_min_m"].setValue(0.08)
    dialog.area_spins["orient_k"].setValue(25)
    dialog._on_accept()

    assert store.area_params.radius_min_m == 0.08
    assert store.area_params.orient_k == 25

    dialog2 = SettingsDialog(store)
    qtbot.addWidget(dialog2)
    dialog2._set_area_params(DEFAULT_AREA_PARAMS)
    assert dialog2.area_params() == DEFAULT_AREA_PARAMS


def test_changing_area_params_invalidates_the_result(qtbot):
    from pps.ui.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    before = window._calc_inputs()
    window.settings_store.apply_updates(area_orient_k=10)
    assert window._calc_inputs() != before
