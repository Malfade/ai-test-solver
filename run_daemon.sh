#!/usr/bin/env bash
# run_daemon.sh — запуск агента в фоновом невидимом режиме (Daemon)

DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" >/dev/null 2>&1 && pwd )"
cd "$DIR"

PID_FILE="$DIR/agent.pid"
LOG_FILE="$DIR/agent.log"

case "$1" in
    start)
        if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
            echo "Агент уже запущен в фоне (PID: $(cat "$PID_FILE"))."
            exit 0
        fi

        echo "Запуск агента в фоновом невидимом режиме..."
        nohup "$DIR/.venv/bin/python" -u "$DIR/main.py" < /dev/null > "$LOG_FILE" 2>&1 &
        PID=$!
        echo $PID > "$PID_FILE"
        echo "✓ Агент запущен в фоне (PID: $PID). Окно терминала закрыто."
        echo "• Включение / пауза: горячая клавиша из .env (по умолчанию <5> или <f9>)"
        echo "• Экстренный сброс: клавиша <6> или <f12>"
        echo "• Логи пишутся в: agent.log"
        ;;

    stop)
        if [ -f "$PID_FILE" ]; then
            PID=$(cat "$PID_FILE")
            echo "Остановка агента (PID: $PID)..."
            kill "$PID" 2>/dev/null || true
            rm -f "$PID_FILE"
            sleep 0.5
            echo "✓ Агент успешно остановлен."
        else
            echo "PID файл не найден. Принудительный поиск..."
            pkill -f "main.py" 2>/dev/null || true
            sleep 0.5
            echo "✓ Все процессы агента остановлены."
        fi
        ;;

    status)
        if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
            echo "● Агент активен и работает в фоне (PID: $(cat "$PID_FILE"))."
            echo "Последние строки лога:"
            tail -n 10 "$LOG_FILE" 2>/dev/null || true
        else
            echo "○ Агент не запущен."
        fi
        ;;

    logs)
        tail -f "$LOG_FILE"
        ;;

    *)
        echo "Использование: ./run_daemon.sh {start|stop|status|logs}"
        exit 1
        ;;
esac
