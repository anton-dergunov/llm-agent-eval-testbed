from enum import Enum


class Intent(str, Enum):
    FREEZE_CARD = "freeze_card"
    DISPUTE = "dispute"
    GENERAL_QUESTION = "general_question"
    TRANSFER_STATUS = "transfer_status"
    OUT_OF_SCOPE = "out_of_scope"
    OTHER = "other"


KNOWN_CATEGORIES = {i.value for i in Intent}

# Which flow (scenario directory / eval grouping) each intent belongs to.
# Scenario data uses `flow` and this table to resolve expected intent without a
# second hand-maintained map.
FLOW_TO_INTENT = {
    "freeze": Intent.FREEZE_CARD,
    "dispute": Intent.DISPUTE,
    "knowledge": Intent.GENERAL_QUESTION,
    "status": Intent.TRANSFER_STATUS,
    "oos": Intent.OUT_OF_SCOPE,
}
