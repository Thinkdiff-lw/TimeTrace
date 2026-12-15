"""
系统音频播放检测：判断当前扬声器是否有声音输出。

用途：看视频/听课时即使不碰鼠标键盘，只要在出声，就应判为"活跃"，
不能算挂机。依赖 pycaw（封装 Windows Core Audio）。

若 pycaw 未安装或调用失败，则降级为"始终返回无声"，不影响主流程。
"""

_meter = None
_available = True


def _get_meter():
    global _meter
    if _meter is None:
        from ctypes import cast, POINTER
        import comtypes
        from comtypes import CLSCTX_ALL, CoCreateInstance
        from pycaw.pycaw import IAudioMeterInformation
        from pycaw.api.mmdeviceapi import IMMDeviceEnumerator
        from pycaw.constants import CLSID_MMDeviceEnumerator

        comtypes.CoInitialize()
        enumerator = CoCreateInstance(CLSID_MMDeviceEnumerator, IMMDeviceEnumerator, CLSCTX_ALL)
        device = enumerator.GetDefaultAudioEndpoint(0, 0)  # eRender, eConsole
        interface = device.Activate(IAudioMeterInformation._iid_, CLSCTX_ALL, None)
        _meter = cast(interface, POINTER(IAudioMeterInformation))
    return _meter


def get_audio_peak() -> float:
    """当前主输出的音量峰值 0.0~1.0；出错或不可用返回 0.0。"""
    global _meter, _available
    if not _available:
        return 0.0
    try:
        return float(_get_meter().GetPeakValue())
    except Exception:
        _meter = None  # 设备可能变化，下次重建
        return 0.0


def is_audio_playing(threshold: float = 0.0005) -> bool:
    """是否正在出声（峰值超过阈值）。"""
    return get_audio_peak() > threshold


def self_check() -> bool:
    """启动时探测音频接口是否可用。"""
    global _available
    try:
        _get_meter().GetPeakValue()
        _available = True
    except Exception:
        _available = False
    return _available
