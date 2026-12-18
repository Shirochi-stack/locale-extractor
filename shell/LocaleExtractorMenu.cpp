// Windows 11 top-level context menu entry for Locale Extractor.
//
// Explorer's new (Windows 11) menu only shows IExplorerCommand handlers that
// belong to a package, so this DLL is registered through a sparse package
// (see AppxManifest.xml). It shows "Locale Extractor (Japanese)" on .zip files
// with a submenu, and runs LocaleExtractor.exe from the same folder.

#include <windows.h>
#include <shobjidl_core.h>
#include <shellapi.h>
#include <shlwapi.h>
#include <new>
#include <string>

// {A4DDA4FA-BBED-4344-8FDB-CF693A82D6E9}
static const CLSID CLSID_LocaleExtractorMenu =
    {0xa4dda4fa, 0xbbed, 0x4344, {0x8f, 0xdb, 0xcf, 0x69, 0x3a, 0x82, 0xd6, 0xe9}};

static HMODULE g_module = nullptr;
static long g_objects = 0;
static long g_locks = 0;

static std::wstring ModuleDir() {
    wchar_t buf[MAX_PATH * 4];
    DWORD n = GetModuleFileNameW(g_module, buf, ARRAYSIZE(buf));
    std::wstring path(buf, n);
    size_t slash = path.find_last_of(L"\\/");
    return slash == std::wstring::npos ? L"" : path.substr(0, slash + 1);
}

enum class Kind { Root, Here, Folder, Open };

class Command;

class CommandEnum final : public IEnumExplorerCommand {
public:
    explicit CommandEnum(ULONG pos = 0) : pos_(pos) { InterlockedIncrement(&g_objects); }
    ~CommandEnum() { InterlockedDecrement(&g_objects); }

    IFACEMETHODIMP QueryInterface(REFIID riid, void** ppv) override {
        if (!ppv) return E_POINTER;
        if (riid == IID_IUnknown || riid == IID_IEnumExplorerCommand) {
            *ppv = static_cast<IEnumExplorerCommand*>(this);
            AddRef();
            return S_OK;
        }
        *ppv = nullptr;
        return E_NOINTERFACE;
    }
    IFACEMETHODIMP_(ULONG) AddRef() override { return InterlockedIncrement(&refs_); }
    IFACEMETHODIMP_(ULONG) Release() override {
        long r = InterlockedDecrement(&refs_);
        if (!r) delete this;
        return r;
    }

    IFACEMETHODIMP Next(ULONG celt, IExplorerCommand** out, ULONG* fetched) override;
    IFACEMETHODIMP Skip(ULONG celt) override { pos_ += celt; return pos_ <= kCount ? S_OK : S_FALSE; }
    IFACEMETHODIMP Reset() override { pos_ = 0; return S_OK; }
    IFACEMETHODIMP Clone(IEnumExplorerCommand** out) override {
        *out = new (std::nothrow) CommandEnum(pos_);
        return *out ? S_OK : E_OUTOFMEMORY;
    }

    static constexpr ULONG kCount = 3;

private:
    long refs_ = 1;
    ULONG pos_;
};

class Command final : public IExplorerCommand {
public:
    explicit Command(Kind kind) : kind_(kind) { InterlockedIncrement(&g_objects); }
    ~Command() { InterlockedDecrement(&g_objects); }

    IFACEMETHODIMP QueryInterface(REFIID riid, void** ppv) override {
        if (!ppv) return E_POINTER;
        if (riid == IID_IUnknown || riid == IID_IExplorerCommand) {
            *ppv = static_cast<IExplorerCommand*>(this);
            AddRef();
            return S_OK;
        }
        *ppv = nullptr;
        return E_NOINTERFACE;
    }
    IFACEMETHODIMP_(ULONG) AddRef() override { return InterlockedIncrement(&refs_); }
    IFACEMETHODIMP_(ULONG) Release() override {
        long r = InterlockedDecrement(&refs_);
        if (!r) delete this;
        return r;
    }

    IFACEMETHODIMP GetTitle(IShellItemArray*, LPWSTR* name) override {
        const wchar_t* t = L"Locale Extractor (Japanese)";
        switch (kind_) {
            case Kind::Here:   t = L"Extract here (Japanese)"; break;
            case Kind::Folder: t = L"Extract to \"name\\\" (Japanese)"; break;
            case Kind::Open:   t = L"Open in Locale Extractor..."; break;
            default: break;
        }
        return SHStrDupW(t, name);
    }
    IFACEMETHODIMP GetIcon(IShellItemArray*, LPWSTR* icon) override {
        return SHStrDupW((ModuleDir() + L"halgakos.ico").c_str(), icon);
    }
    IFACEMETHODIMP GetToolTip(IShellItemArray*, LPWSTR* tip) override { *tip = nullptr; return E_NOTIMPL; }
    IFACEMETHODIMP GetCanonicalName(GUID* guid) override { *guid = GUID_NULL; return S_OK; }
    IFACEMETHODIMP GetState(IShellItemArray*, BOOL, EXPCMDSTATE* state) override {
        *state = ECS_ENABLED;
        return S_OK;
    }
    IFACEMETHODIMP GetFlags(EXPCMDFLAGS* flags) override {
        *flags = kind_ == Kind::Root ? ECF_HASSUBCOMMANDS : ECF_DEFAULT;
        return S_OK;
    }
    IFACEMETHODIMP EnumSubCommands(IEnumExplorerCommand** out) override {
        if (kind_ != Kind::Root) { *out = nullptr; return E_NOTIMPL; }
        *out = new (std::nothrow) CommandEnum();
        return *out ? S_OK : E_OUTOFMEMORY;
    }

    IFACEMETHODIMP Invoke(IShellItemArray* items, IBindCtx*) override {
        if (kind_ == Kind::Root || !items) return S_OK;
        std::wstring args = kind_ == Kind::Here ? L"--here" : kind_ == Kind::Folder ? L"--to-folder" : L"";
        DWORD count = 0;
        items->GetCount(&count);
        for (DWORD i = 0; i < count; ++i) {
            IShellItem* item = nullptr;
            if (FAILED(items->GetItemAt(i, &item))) continue;
            LPWSTR path = nullptr;
            if (SUCCEEDED(item->GetDisplayName(SIGDN_FILESYSPATH, &path))) {
                if (!args.empty()) args += L' ';
                args += L'"';
                args += path;
                args += L'"';
                CoTaskMemFree(path);
            }
            item->Release();
        }
        std::wstring exe = ModuleDir() + L"LocaleExtractor.exe";
        HINSTANCE r = ShellExecuteW(nullptr, L"open", exe.c_str(), args.c_str(), nullptr, SW_SHOWNORMAL);
        return reinterpret_cast<INT_PTR>(r) > 32 ? S_OK : E_FAIL;
    }

private:
    long refs_ = 1;
    Kind kind_;
};

IFACEMETHODIMP CommandEnum::Next(ULONG celt, IExplorerCommand** out, ULONG* fetched) {
    static const Kind kinds[kCount] = {Kind::Here, Kind::Folder, Kind::Open};
    ULONG n = 0;
    while (n < celt && pos_ < kCount) {
        out[n] = new (std::nothrow) Command(kinds[pos_++]);
        if (!out[n]) break;
        ++n;
    }
    if (fetched) *fetched = n;
    return n == celt ? S_OK : S_FALSE;
}

class Factory final : public IClassFactory {
public:
    IFACEMETHODIMP QueryInterface(REFIID riid, void** ppv) override {
        if (!ppv) return E_POINTER;
        if (riid == IID_IUnknown || riid == IID_IClassFactory) {
            *ppv = static_cast<IClassFactory*>(this);
            AddRef();
            return S_OK;
        }
        *ppv = nullptr;
        return E_NOINTERFACE;
    }
    IFACEMETHODIMP_(ULONG) AddRef() override { return 2; }
    IFACEMETHODIMP_(ULONG) Release() override { return 1; }
    IFACEMETHODIMP CreateInstance(IUnknown* outer, REFIID riid, void** ppv) override {
        *ppv = nullptr;
        if (outer) return CLASS_E_NOAGGREGATION;
        Command* c = new (std::nothrow) Command(Kind::Root);
        if (!c) return E_OUTOFMEMORY;
        HRESULT hr = c->QueryInterface(riid, ppv);
        c->Release();
        return hr;
    }
    IFACEMETHODIMP LockServer(BOOL lock) override {
        lock ? InterlockedIncrement(&g_locks) : InterlockedDecrement(&g_locks);
        return S_OK;
    }
};

static Factory g_factory;

STDAPI DllGetClassObject(REFCLSID clsid, REFIID riid, void** ppv) {
    if (clsid != CLSID_LocaleExtractorMenu) {
        *ppv = nullptr;
        return CLASS_E_CLASSNOTAVAILABLE;
    }
    return g_factory.QueryInterface(riid, ppv);
}

STDAPI DllCanUnloadNow() { return (g_objects == 0 && g_locks == 0) ? S_OK : S_FALSE; }

BOOL APIENTRY DllMain(HMODULE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        g_module = module;
        DisableThreadLibraryCalls(module);
    }
    return TRUE;
}
