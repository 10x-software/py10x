import inspect
from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt, QVariant
from PyQt6.QtWidgets import QAbstractItemView, QAbstractScrollArea, QHeaderView, QTableView

from core_10x.traitable import Trait, Traitable

from ui_10x.table_header_view import HeaderModel, HeaderView
from ui_10x.traitable_view import TraitableView
import ui_10x.platform_interface as i


class Model(QAbstractTableModel):
    def __init__(self, model: HeaderModel, data, parent = None):
        super().__init__(parent = parent)
        self.model      = model
        self.m_data     = data
        self.col2name   = { i: name for i, name in enumerate( model.traits ) }
        self.name2col   = { name: i for i, name in self.col2name.items() }

    def trait_name(self, col: int) -> str:
        return self.col2name.get(col)

    def rowCount(self, parent = None, *args, **kwargs):
        return len(self.m_data)

    def columnCount( self, parent = None, *args, **kwargs ):
        if not self.m_data:
            return 0
        return len(self.col2name)

    #-- TODO: comment out when HeaderView is working
    def headerData(self, section, orientation, role = None):
        if role == Qt.ItemDataRole.DisplayRole:
            if orientation == Qt.Orientation.Horizontal:
                return list(self.model.header_structure.values())[section]

        return None

    def data(self, index: QModelIndex, role: int = None):
        if role == Qt.ItemDataRole.UserRole:
            return self.model

        entity: Traitable   = self.m_data[index.row()]
        trait_name          = self.col2name.get(index.column())

        cls             = entity.__class__
        trait: Trait    = cls.trait(trait_name)
        if role == Qt.ItemDataRole.DisplayRole and index.isValid():
            if trait:
                value   = entity.get_trait_value(trait)
                text    = trait.to_str(value)
            else:
                text = ''
            return text

        # Lazy: utils → platform → this module; avoid import-time cycle.
        from ui_10x.utils import UxStyleSheet, ux_text_alignment
        if role == Qt.ItemDataRole.ForegroundRole:
            sh = entity.get_style_sheet(trait)
            return UxStyleSheet.fg_color(sh)

        if role == Qt.ItemDataRole.BackgroundRole:
            sh = entity.get_style_sheet(trait)
            return UxStyleSheet.bg_color(sh)

        if role == Qt.ItemDataRole.TextAlignmentRole:
            return ux_text_alignment(trait.ui_hint.param('align_h', 0), horizontal = True)

        return QVariant()

    def set_data(self, i: QModelIndex, dummy, role = None) -> bool:
        self.dataChanged.emit(i, i)
        return True

    def change_data(self, row: int, trait_name: str):
        col = self.name2col.get(trait_name)
        #i = QModelIndex(row, col)
        i = self.index(row, col)
        self.set_data(i, None, role = None)

    def insertRows(self, row: int, num_rows: int, parent = None, *args, **kwargs) -> bool:
        #self.beginInsertRows( QModelIndex(), row, row + num_rows )
        return True

    def extendData(self, data) -> bool:
        """
        :param data: an iterable of entities
        :return: True if model reset happened as well
        """
        if data:
            the_data = self.m_data
            is_empty = not bool(the_data)
            if is_empty:
                self.beginResetModel()

            first   = len(the_data)
            last    = first + len(data) - 1
            self.beginInsertRows(QModelIndex(), first, last)
            the_data.extend(data)
            self.insertRows(first, len(data))
            self.endInsertRows()

            if is_empty:
                self.endResetModel()
            return is_empty

    def entity(self, row: int) -> Traitable:
        return self.m_data[row]

class TableView(QTableView):
    def __init__(self, entities_or_class, view: TraitableView = None):
        assert entities_or_class, 'first arg must not be empty'

        if inspect.isclass(entities_or_class):
            assert issubclass(entities_or_class, Traitable), 'first arg is a class, but not a subclass of Traitable'
            proto       = entities_or_class
            entities    = []
        else:
            entities    = entities_or_class
            proto       = entities[0].__class__

        if not view:
            view = TraitableView.default(proto)

        super().__init__()
        self.wheel_enabled          = True
        self.selection_callback     = None

        hv = HeaderView(view, parent = self)
        hv.setStretchLastSection(True)

        self.setHorizontalHeader(hv)
        model = Model(hv.m_model, entities, self)
        self.setModel(model)

        self.setAlternatingRowColors(True)
        self.resizeColumnsToContents()

        self.setSizeAdjustPolicy(QAbstractScrollArea.SizeAdjustPolicy.AdjustToContents)

    def wheelEvent(self, *args, **kwargs):
        if self.wheel_enabled:
            QTableView.wheelEvent(self, args[0])

    def keyPressEvent(self, *args, **kwargs):
        if self.wheel_enabled:
            QTableView.keyPressEvent(self, args[0])

    def mousePressEvent(self, mouse_event):
        pos = mouse_event.position()    #-- QPointF
        row = self.rowAt(int(pos.y()))
        col = self.columnAt(int(pos.x()))
        if row == -1 or col == -1:
            return

        entity      = self.model().entity(row)
        trait_name  = self.model().trait_name(col)
        if not trait_name:
            return

        # Lazy: top-level import cycles via platform → table_view → traitable_editor.
        from ui_10x.traitable_editor import TraitableEditor
        editor_class    = TraitableEditor.find_editor_class(entity.__class__)     #-- no alternative packages, look under ui subdir only
        mouse_btn       = mouse_event.button()
        if mouse_btn == Qt.MouseButton.LeftButton:
            cb = editor_class.left_mouse_callback(trait_name)
        elif mouse_btn == Qt.MouseButton.RightButton:
            cb = editor_class.right_mouse_callback(trait_name)
        else:
            return

        if cb:
            cb(self, entity)
        else:
            super().mousePressEvent(mouse_event)

    def render_traitable(self, row: int, entity: Traitable | None):
        last_col    = len(self.model().col2name) - 1
        first_index = self.model().createIndex(row, 0)
        last_index  = self.model().createIndex(row, last_col)
        self.model().dataChanged.emit(first_index, last_index)

    def extend_data(self, data):
        if self.model().extendData(data):
            self.resizeColumnsToContents()
            #self.resizeRowsToContents()

    def fit_to_content(self):
        hv = self.horizontalHeader()
        hv.setStretchLastSection(False)
        hv.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.model().rowsInserted.connect(self.resizeColumnsToContents)   #-- the mode itself ignores added rows

    def selection_changed_connect(self, bound_method):
        self.selection_callback = bound_method
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)

    def selectionChanged(self, selected, deselected):
        super().selectionChanged(selected, deselected)
        if self.selection_callback:
            rows = self.selectionModel().selectedRows()
            self.selection_callback(self.model().entity(rows[0].row()) if rows else None)

i.TableView.register(TableView)
i.HorizontalHeader.register(HeaderView)
