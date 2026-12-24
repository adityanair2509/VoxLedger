import pytest
from app.ai.intent import Message, classify, route
from app.schemas.models import Intent

class Provider:
    name = "gemini"
    def predict_many(self, message):
        return [Intent.CREATE_INVOICE, Intent.RECORD_PAYMENT, Intent.CREATE_INVOICE]

def test_two_actions_ask_order():
    result=route(classify(Message(text="bill and payment"),Provider()))
    assert result["intent"] is None
    assert result["intents"]==[Intent.CREATE_INVOICE,Intent.RECORD_PAYMENT]
    assert result["status"]=="choose_action"
    assert len(result["choices"])==2
    assert not result["executed"]

def test_local_single_keeps_contract():
    result=route(classify(Message(text="hello")))
    assert result["intent"]==Intent.GREETING
    assert result["intents"]==[Intent.GREETING]
    assert result["choices"]==[]

