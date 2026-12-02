#include <windows.h>
#include <setupapi.h>
#include <newdev.h>
#include <stdio.h>
#include <wchar.h>

static const wchar_t hardware_id[] = L"*MSLOOP\0";

static int fail(const wchar_t *operation, DWORD error)
{
    fwprintf(stderr, L"%ls failed (Windows error %lu).\n", operation, error);
    return 1;
}

static int install(const wchar_t *inf)
{
    wchar_t class_name[256];
    wchar_t instance[256];
    GUID class_guid;
    if (!SetupDiGetINFClassW(inf, &class_guid, class_name, ARRAYSIZE(class_name), NULL))
        return fail(L"Read netloop.inf", GetLastError());

    HDEVINFO devices = SetupDiCreateDeviceInfoList(&class_guid, NULL);
    if (devices == INVALID_HANDLE_VALUE)
        return fail(L"Create device list", GetLastError());

    SP_DEVINFO_DATA device = { .cbSize = sizeof(device) };
    BOOL registered = FALSE;
    DWORD error = ERROR_SUCCESS;
    BOOL reboot = FALSE;
    if (!SetupDiCreateDeviceInfoW(devices, class_name, &class_guid, NULL, NULL,
                                 DICD_GENERATE_ID, &device) ||
        !SetupDiSetDeviceRegistryPropertyW(devices, &device, SPDRP_HARDWAREID,
                                          (const BYTE *)hardware_id, sizeof(hardware_id)) ||
        !SetupDiCallClassInstaller(DIF_REGISTERDEVICE, devices, &device)) {
        error = GetLastError();
    } else {
        registered = TRUE;
        if (!UpdateDriverForPlugAndPlayDevicesW(NULL, hardware_id, inf, INSTALLFLAG_NONINTERACTIVE, &reboot) ||
            !SetupDiGetDeviceInstanceIdW(devices, &device, instance, ARRAYSIZE(instance), NULL))
            error = GetLastError();
    }
    if (error != ERROR_SUCCESS && registered)
        SetupDiCallClassInstaller(DIF_REMOVE, devices, &device);

    SetupDiDestroyDeviceInfoList(devices);
    if (error != ERROR_SUCCESS)
        return fail(L"Install Microsoft KM-TEST Loopback Adapter", error);
    wprintf(L"%ls\n", instance);
    return reboot ? 2 : 0;
}

static int remove_adapter(const wchar_t *instance)
{
    HDEVINFO devices = SetupDiCreateDeviceInfoList(NULL, NULL);
    if (devices == INVALID_HANDLE_VALUE)
        return fail(L"Create device list", GetLastError());

    SP_DEVINFO_DATA device = { .cbSize = sizeof(device) };
    DWORD error = ERROR_SUCCESS;
    wchar_t ids[1024] = {0};
    DWORD type;
    if (!SetupDiOpenDeviceInfoW(devices, instance, NULL, 0, &device)) {
        error = GetLastError();
        if (error == ERROR_NO_SUCH_DEVINST)
            error = ERROR_SUCCESS;
    } else if (!SetupDiGetDeviceRegistryPropertyW(devices, &device, SPDRP_HARDWAREID, &type,
                                                 (BYTE *)ids, sizeof(ids), NULL)) {
        error = GetLastError();
    } else if (type != REG_MULTI_SZ || _wcsicmp(ids, hardware_id) != 0) {
        error = ERROR_INVALID_DATA;
    } else if (!SetupDiCallClassInstaller(DIF_REMOVE, devices, &device)) {
        error = GetLastError();
    }
    SetupDiDestroyDeviceInfoList(devices);
    return error == ERROR_SUCCESS ? 0 : fail(L"Remove Microsoft KM-TEST Loopback Adapter", error);
}

int wmain(int argc, wchar_t **argv)
{
    if (argc == 3 && wcscmp(argv[1], L"install") == 0)
        return install(argv[2]);
    if (argc == 3 && wcscmp(argv[1], L"remove") == 0)
        return remove_adapter(argv[2]);

    fwprintf(stderr, L"Usage: netstorage-loopback install <netloop.inf> | remove <device instance>\n");
    return 1;
}
