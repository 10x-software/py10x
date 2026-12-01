import rio


class LabeledCheckBox(rio.Component):
    label: str                                              = ''
    is_on: bool                                             = False
    is_sensitive: bool                                      = True
    on_change: rio.EventHandler[rio.CheckboxChangeEvent]    = None

    async def _on_change(self, event: rio.CheckboxChangeEvent):
        self.is_on = event.is_on
        await self.call_event_handler(self.on_change, event)

    def build(self):
        #-- not self.bind().is_on: see LineEditComponent.build
        return rio.Row(
            rio.Text(self.label),
            rio.Checkbox(
                is_on           = self.is_on,
                is_sensitive    = self.is_sensitive,
                on_change       = self._on_change,
            ),
        )
