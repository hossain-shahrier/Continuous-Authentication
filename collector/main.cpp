#include <windows.h>
#include <iostream>
#include <string>
#include <atomic>
#include <cstring>

// Named pipe and hook handles
HANDLE hPipe = INVALID_HANDLE_VALUE;
HHOOK hHook = NULL;
LARGE_INTEGER frequency;

// Ring buffer: hook writes, writer thread drains
static constexpr size_t RING_SIZE = 4096;
char ringBuffer[RING_SIZE];
std::atomic<size_t> ringHead{0};  // next write position
std::atomic<size_t> ringTail{0};  // next read position
std::atomic<uint64_t> droppedEvents{0};

CRITICAL_SECTION ringCs;
HANDLE writerWakeEvent = NULL;
std::atomic<bool> running{true};

static size_t ringUsed() {
    size_t head = ringHead.load(std::memory_order_acquire);
    size_t tail = ringTail.load(std::memory_order_acquire);
    if (head >= tail) return head - tail;
    return RING_SIZE - tail + head;
}

static size_t ringFree() {
    return RING_SIZE - 1 - ringUsed();
}

static bool ringPush(const char* data, size_t len) {
    if (len > ringFree()) return false;

    EnterCriticalSection(&ringCs);
    size_t head = ringHead.load(std::memory_order_relaxed);
    for (size_t i = 0; i < len; ++i) {
        ringBuffer[head] = data[i];
        head = (head + 1) % RING_SIZE;
    }
    ringHead.store(head, std::memory_order_release);
    LeaveCriticalSection(&ringCs);
    return true;
}

static size_t ringPop(char* out, size_t maxLen) {
    EnterCriticalSection(&ringCs);
    size_t tail = ringTail.load(std::memory_order_relaxed);
    size_t head = ringHead.load(std::memory_order_acquire);
    size_t count = 0;
    while (count < maxLen && tail != head) {
        out[count++] = ringBuffer[tail];
        tail = (tail + 1) % RING_SIZE;
    }
    ringTail.store(tail, std::memory_order_release);
    LeaveCriticalSection(&ringCs);
    return count;
}

static bool reconnectPipe() {
    if (hPipe != INVALID_HANDLE_VALUE) {
        DisconnectNamedPipe(hPipe);
        CloseHandle(hPipe);
        hPipe = INVALID_HANDLE_VALUE;
    }
    hPipe = CreateNamedPipeA(
        "\\\\.\\pipe\\ContinuousAuthPipe",
        PIPE_ACCESS_OUTBOUND,
        PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT,
        1, 4096, 4096, 0, NULL);
    if (hPipe == INVALID_HANDLE_VALUE) return false;
    BOOL ok = ConnectNamedPipe(hPipe, NULL);
    if (!ok && GetLastError() != ERROR_PIPE_CONNECTED) return false;
    std::cout << "Pipe client (re)connected.\n";
    return true;
}

static DWORD WINAPI WriterThread(LPVOID) {
    char drain[512];
    while (running.load()) {
        WaitForSingleObject(writerWakeEvent, 50);

        if (hPipe == INVALID_HANDLE_VALUE) continue;

        size_t n = ringPop(drain, sizeof(drain));
        if (n == 0) continue;

        DWORD written = 0;
        if (!WriteFile(hPipe, drain, static_cast<DWORD>(n), &written, NULL)) {
            DWORD err = GetLastError();
            if (err == ERROR_BROKEN_PIPE || err == ERROR_NO_DATA || err == ERROR_PIPE_NOT_CONNECTED) {
                reconnectPipe();
            }
        }
    }
    return 0;
}

LRESULT CALLBACK KeyboardProc(int nCode, WPARAM wParam, LPARAM lParam) {
    if (nCode >= 0) {
        KBDLLHOOKSTRUCT* kb = (KBDLLHOOKSTRUCT*)lParam;

        LARGE_INTEGER currentTime;
        QueryPerformanceCounter(&currentTime);
        long long timestamp_us = (currentTime.QuadPart * 1000000LL) / frequency.QuadPart;

        const char* action =
            (wParam == WM_KEYDOWN || wParam == WM_SYSKEYDOWN) ? "PRESS" : "RELEASE";

        std::string payload = std::string(action) + "," +
                              std::to_string(kb->vkCode) + "," +
                              std::to_string(timestamp_us) + "\n";

        if (!ringPush(payload.c_str(), payload.size())) {
            droppedEvents.fetch_add(1, std::memory_order_relaxed);
        } else {
            SetEvent(writerWakeEvent);
        }
    }
    return CallNextHookEx(hHook, nCode, wParam, lParam);
}

int main() {
    QueryPerformanceFrequency(&frequency);
    InitializeCriticalSection(&ringCs);
    writerWakeEvent = CreateEventA(NULL, FALSE, FALSE, NULL);

    std::cout << "Creating Named Pipe: \\\\.\\pipe\\ContinuousAuthPipe\n";
    hPipe = CreateNamedPipeA(
        "\\\\.\\pipe\\ContinuousAuthPipe",
        PIPE_ACCESS_OUTBOUND,
        PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT,
        1, 4096, 4096, 0, NULL);

    if (hPipe == INVALID_HANDLE_VALUE) {
        std::cerr << "Failed to create pipe. Error: " << GetLastError() << "\n";
        return 1;
    }

    std::cout << "Waiting for Python engine to connect...\n";
    if (!ConnectNamedPipe(hPipe, NULL) && GetLastError() != ERROR_PIPE_CONNECTED) {
        std::cerr << "ConnectNamedPipe failed. Error: " << GetLastError() << "\n";
        CloseHandle(hPipe);
        return 1;
    }
    std::cout << "Client connected. Starting keystroke capture...\n";

    HANDLE writer = CreateThread(NULL, 0, WriterThread, NULL, 0, NULL);

    hHook = SetWindowsHookEx(WH_KEYBOARD_LL, KeyboardProc, NULL, 0);
    if (!hHook) {
        std::cerr << "SetWindowsHookEx failed. Error: " << GetLastError() << "\n";
        std::cerr << "Try running as Administrator.\n";
        running.store(false);
        if (writer) {
            SetEvent(writerWakeEvent);
            WaitForSingleObject(writer, 2000);
            CloseHandle(writer);
        }
        CloseHandle(hPipe);
        return 1;
    }

    MSG msg;
    while (GetMessage(&msg, NULL, 0, 0)) {
        TranslateMessage(&msg);
        DispatchMessage(&msg);
        uint64_t dropped = droppedEvents.exchange(0);
        if (dropped > 0) {
            std::cerr << "Warning: dropped " << dropped << " events (ring buffer full)\n";
        }
    }

    running.store(false);
    SetEvent(writerWakeEvent);
    if (writer) {
        WaitForSingleObject(writer, 2000);
        CloseHandle(writer);
    }
    UnhookWindowsHookEx(hHook);
    CloseHandle(hPipe);
    CloseHandle(writerWakeEvent);
    DeleteCriticalSection(&ringCs);
    return 0;
}
