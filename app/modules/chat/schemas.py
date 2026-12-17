#数据模型，pydantic相关类的模块
#接收参数和响应结果
from pydantic import BaseModel,Field


class ChatRequest(BaseModel):
    thread_id:str
    message:str=Field(min_length=1)

