from PySide6 import QtWidgets

WIDTH = 400


def fix_size(dialog, text):
    """Ties the size of the dialog to its content, so it can't be maximized and the wrapped text always fits."""
    text.setFixedWidth(WIDTH)
    dialog.layout().setSizeConstraint(QtWidgets.QLayout.SizeConstraint.SetFixedSize)
