from engine.operations.copy import CopyOperation
from engine.operations.static import StaticOperation
from engine.operations.compute import ComputeOperation
from engine.operations.conditional import ConditionalOperation
from engine.operations.datetime_format import DateTimeFormatOperation
from engine.operations.regex_extract import RegexExtractOperation
from engine.operations.remove_affix import RemoveAffixOperation
from engine.operations.add_affix import AddAffixOperation
from engine.operations.map import MapOperation
from engine.operations.lookup import LookupOperation
from engine.operations.filter import FilterOperation

OPERATION_REGISTRY = {
    "copy": CopyOperation,
    "static": StaticOperation,
    "compute": ComputeOperation,
    "conditional": ConditionalOperation,
    "datetime_format": DateTimeFormatOperation,
    "regex_extract": RegexExtractOperation,
    "remove_affix": RemoveAffixOperation,
    "add_affix": AddAffixOperation,
    "map": MapOperation,
    "lookup": LookupOperation,
    "filter": FilterOperation,
}
