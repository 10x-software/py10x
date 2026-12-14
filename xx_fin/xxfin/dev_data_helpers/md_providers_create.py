from xxfin.bbg.bbg_base_md_adapters import BbgMdAdapter
from xxfin.bbg.bbg_md_reader import BbgMdReader
from xxfin.dev_data_helpers.data_creator import DataCreator
from xxfin.md_source import MdProvider


def run():
    #-- BBG: Bloomberg itself; None is its default pricing source
    DataCreator.create(
        MdProvider,
        (
            dict(
                name            = 'BBG',
                adapter_base    = BbgMdAdapter,
                reader          = BbgMdReader(),
                snapshots       = dict(CLOSE = None),
            ),
        ),
    )

if __name__ == '__main__':
    run()
