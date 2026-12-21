# Интеллектуальный Desktop-Агент для прохождения тестов

Автономный агент на Python для решения онлайн-тестов, перехватывающий управление экраном, клавиатурой и мышью по горячей клавише с мультимодальным AI-анализом (Vision LLM).

## Архитектура
Проект спроектирован по стандарту **Clean Architecture / Enterprise**:
- **Domain Layer (`src/domain/`):** Абстрактные интерфейсы (`IScreenReader`, `IInputController`, `ITestSolver`, `IEventListener`) и типизированные DTO.
- **Infrastructure Layer (`src/infrastructure/`):**
  - Захват экрана без лагов (`MSS`).
  - Безопасная эмуляция ввода (`SafeInputController` с `FailSafe` и защитой от зависаний).
  - Глобальный асинхронный перехват горячих клавиш (`pynput`).
  - Мультимодальный агент решения тестов (`VLMVisionSolver` на базе Gemini/OpenAI API).
- **Service Layer (`src/services/`):**
  - `SafetyGuardService`: Валидация экранных координат, защита от выхода за границы и фильтрация опасных сочетаний клавиш.
  - `AgentOrchestrator`: Конечный автомат (State Machine).

---

## Быстрый старт

### 1. Установка зависимостей
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Настройка конфигурации
Скопируйте шаблон окружения и укажите ваш API-ключ:
```bash
cp .env.example .env
```
В файле `.env` укажите ключ:
```ini
LLM_API_KEY=ваш_ключ_api
LLM_MODEL=gemini-2.5-flash
```

### 3. Запуск агента
```bash
python main.py
```

---

## Управление и безопасность
- **Активация/Пауза:** `Ctrl + Alt + T` (нажмите, когда открыт вопрос теста на экране).
- **Экстренный сброс (Kill-Switch):** `Ctrl + Alt + K` (мгновенно сбрасывает управление и отпускает все клавиши).
- **FailSafe:** Резкий рывок мыши в любой из углов экрана мгновенно остановит выполнение.
