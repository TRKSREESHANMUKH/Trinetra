# import os

# from fastapi import APIRouter, HTTPException
# from pydantic import BaseModel
# # from twilio.rest import Client

# router = APIRouter()


# class SMSRequest(BaseModel):
#     phone: str
#     message: str


# @router.post("/send-sms")
# def send_sms(request: SMSRequest):
#     try:
#         client = Client(
#             os.getenv("TWILIO_ACCOUNT_SID"),
#             os.getenv("TWILIO_AUTH_TOKEN"),
#         )

#         message = client.messages.create(
#             body=request.message,
#             from_=os.getenv("TWILIO_PHONE_NUMBER"),
#             to=request.phone,
#         )

#         return {
#             "success": True,
#             "sid": message.sid,
#         }

#     except Exception as e:
#         raise HTTPException(status_code=500, detail=str(e))