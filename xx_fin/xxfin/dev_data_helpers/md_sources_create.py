from xxfin.dev_data_helpers.data_creator import DataCreator
from xxfin.md_source import MdSource

data = (
    dict(name = 'XX_DEV', default_provider = 'XX_DEV'),
)

def run():
    DataCreator.create(MdSource, data)

if __name__ == '__main__':
    run()
