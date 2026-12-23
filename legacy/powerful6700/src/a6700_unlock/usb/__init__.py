"""Optional USB runtime; imports never enumerate or claim devices."""

# Sony INZONE Buds receiver in PC and PS5/mobile modes.
INZONE_BUDS_PIDS = frozenset({0x0EC2, 0x0EC3})


def msc_connection_hint(product_ids, host):
    """Describe known Sony USB modes from a passive host inventory."""
    ids = [pid for pid in product_ids if pid not in INZONE_BUDS_PIDS]
    if not ids:
        return f'{host} 未发现 MSC 相机。请唤醒相机，用支持数据传输的 USB 线直连电脑，在机身选择影像传输（MSC），然后重新连接。'
    if sum(pid in (0x047d, 0x0e76) for pid in ids) > 1:
        return '检测到多台 Sony MSC 设备，请只连接一台目标相机。'
    if set(ids) <= {0x0e78, 0x0641}:
        return f'{host} 检测到电脑遥控模式，未发现 MSC 相机。请在机身将 USB 连接模式切换为海量存储器（MSC），再重新连接。'
    if set(ids) == {0x04ef}:
        return f'{host} 当前仅识别到 USB 供电模式，未发现 MSC 相机。请检查数据线并在机身选择影像传输（MSC）。'
    return None
