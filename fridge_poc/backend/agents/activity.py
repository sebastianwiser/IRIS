"""Fridge activity settings on the shared IRIS activity log."""
from iris.activity import Activity as IrisActivity, activity_sink  # noqa: F401  (activity_sink is re-exported)


class Activity(IrisActivity):
    def __init__(self):
        super().__init__(
            preview_args={"search_nutrition": ("query",), "inventory_report": ("threshold_percent",)},
            # The receipt review is read back from activity, so keep all of it.
            output_limits={"propose_receipt_items": 200000},
        )
