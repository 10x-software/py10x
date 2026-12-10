from xxfin.dev_data_helpers.data_creator import DataCreator
from xxfin.md_source import MdSnapshot

data = (
    dict(name = 'CLOSE'),
    dict(name = 'MANUAL', ingested = False),
)

def run():
    DataCreator.create(MdSnapshot, data)

if __name__ == '__main__':
    run()
