from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field


class AgentState(str, Enum):
    IDLE = "IDLE"
    CAPTURING = "CAPTURING"
    ANALYZING = "ANALYZING"
    EXECUTING = "EXECUTING"
    STOPPED = "STOPPED"
    ERROR = "ERROR"


class ActionType(str, Enum):
    CLICK = "CLICK"
    DOUBLE_CLICK = "DOUBLE_CLICK"
    TYPE_TEXT = "TYPE_TEXT"
    PRESS_KEY = "PRESS_KEY"
    HOTKEY = "HOTKEY"
    SCROLL = "SCROLL"
    WAIT = "WAIT"
    LISTEN_AND_TRANSCRIBE = "LISTEN_AND_TRANSCRIBE"
    LISTEN_AND_ANSWER = "LISTEN_AND_ANSWER"
    DRAG_AND_DROP = "DRAG_AND_DROP"
    COMPLETE_READING_PASSAGE = "COMPLETE_READING_PASSAGE"
    FINISH = "FINISH"


class ActionCommand(BaseModel):
    """
    Атомарная команда действия манипулятора
    """
    action: ActionType
    x: Optional[int] = Field(default=None, description="Абсолютная координата X на экране (или начало драга)")
    y: Optional[int] = Field(default=None, description="Абсолютная координата Y на экране (или начало драга)")
    end_x: Optional[int] = Field(default=None, description="Конечная координата X для выделения/drag")
    end_y: Optional[int] = Field(default=None, description="Конечная координата Y для выделения/drag")
    start_box: Optional[List[int]] = Field(default=None, description="box_2d начального слова для выделения")
    end_box: Optional[List[int]] = Field(default=None, description="box_2d конечного слова для выделения")
    text: Optional[str] = Field(default=None, description="Текст для ввода (для TYPE_TEXT)")
    words_sequence: Optional[List[str]] = Field(default=None, description="Список недостающих окончаний слов для сквозного ввода в Read and Complete")
    key: Optional[str] = Field(default=None, description="Название клавиши (например 'enter', 'tab', 'down')")
    scroll_amount: Optional[int] = Field(default=None, description="Количество кликов скролла (отрицательное - вниз)")
    wait_seconds: Optional[float] = Field(default=None, description="Время паузы в секундах")
    audio_button_box: Optional[List[int]] = Field(default=None, description="box_2d синей кнопки динамика")
    input_field_box: Optional[List[int]] = Field(default=None, description="box_2d поля ввода текста")
    reasoning: Optional[str] = Field(default="", description="Обоснование действия агентом")


class DecisionPlan(BaseModel):
    """
    План действий от Vision-модели на текущем шаге
    """
    task_understanding: str = Field(description="Краткое описание того, что изображено на экране и какой вопрос решается")
    is_test_finished: bool = Field(default=False, description="Признак завершения теста")
    actions: List[ActionCommand] = Field(default_factory=list, description="Список последовательных действий")
