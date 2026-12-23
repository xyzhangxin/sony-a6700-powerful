package legacy

import (
	"bytes"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"maps"
	"slices"
	"strings"

	"github.com/sony-a6700-ftp/powerbox-installer/internal/assets"
	"github.com/sony-a6700-ftp/powerbox-installer/internal/usb"
)

type CloseRule struct {
	ID          string
	Name        string
	Safe        []string
	Active      []string
	Target      string
	TargetLabel string
	AutoCapable bool
	Instruction string
}

var CloseRules = map[string]CloseRule{
	"ftp": {
		ID: "ftp", Name: "FTP", Safe: []string{"off"}, Active: []string{"on"},
		Target: "off", TargetLabel: "关", AutoCapable: true,
		Instruction: "停止 FTP 传输并关闭 FTP 功能，将绑定 FTP 的自定义键改为其他功能，确认传输与介质释放。",
	},
	"sound": {
		ID: "sound", Name: "电子快门声音", Safe: []string{"on", "off"}, Active: []string{"electronic-only", "except-shutter"},
		Target: "on", TargetLabel: "开", AutoCapable: true,
		Instruction: "将音频信号从新增选项切回「开」（或「关」）。",
	},
	"shutter": {
		ID: "shutter", Name: "关机快门帘", Safe: []string{"off"}, Active: []string{"on"},
		Target: "off", TargetLabel: "关", AutoCapable: true,
		Instruction: "将「关机时快门」设为「关」。",
	},
	"exposure": {
		ID: "exposure", Name: "灵活曝光", Safe: []string{"pasm"}, Active: []string{"flexible"},
		Target: "pasm", TargetLabel: "P/A/S/M模式", AutoCapable: true,
		Instruction: "停止录像、退出存储调用，将视频自定义键的「Av/Tv/ISO自动/手动切换」改为其他功能，再将曝光控制类型切回「P/A/S/M模式」。",
	},
	"native_english": {
		ID: "native_english", Name: "原生英文菜单", Safe: []string{"chinese"}, Active: []string{"english", "other"},
		Target: "chinese", TargetLabel: "简体中文", AutoCapable: false,
		Instruction: "请在相机「Language / 语言」菜单中切换回「简体中文」，等待保存后重新检查。",
	},
	"cine_ei": {
		ID: "cine_ei", Name: "Cine EI / EI快速", Safe: []string{"off", "flexible-iso"}, Active: []string{"cine-ei-quick", "cine-ei"},
		Target: "off", TargetLabel: "关", AutoCapable: true,
		Instruction: "停止录像、退出存储调用，将视频自定义键的「Base ISO切换」改为其他功能，再将 Log拍摄 切回「关」或「灵活ISO」。",
	},
}

var settingOrder = []string{"ftp", "sound", "shutter", "exposure", "cine_ei"}

type settingMeta struct {
	paramID   uint32
	fieldName string
	backupKey uint32
	values    []string
}

var settingsMeta = map[string]settingMeta{
	"ftp":      {0x5a5, "setting_ftp_function", 0x02cf03e0, []string{"on", "off"}},
	"sound":    {0x69a, "setting_audio_signals", 0x02cf048b, []string{"on", "electronic-only", "except-shutter", "off"}},
	"shutter":  {0x6b2, "setting_image_sensor_barrier", 0x02cf04a0, []string{"on", "off"}},
	"exposure": {0x497, "setting_movie_exposure_mode_setting", 0x02cf02ae, []string{"pasm", "flexible"}},
	"cine_ei":  {0x467, "setting_log_shooting", 0x02cf1018, []string{"off", "flexible-iso", "cine-ei-quick", "cine-ei"}},
}

var exposureKeyIDs = map[uint32]bool{
	0x614: true, 0x615: true, 0x616: true, 0x61d: true, 0x61e: true,
	0x61f: true, 0x620: true, 0x622: true, 0x623: true, 0x625: true,
}

type closeStateManifest struct {
	Kind          uint32 `json:"kind"`
	ResponseBytes uint32 `json:"response_bytes"`
	PayloadSHA256 string `json:"payload_sha256"`
	Fields        []struct {
		ID    uint32 `json:"id"`
		Name  string `json:"name"`
		Width uint32 `json:"width"`
	} `json:"fields"`
	Guards []json.RawMessage `json:"guards"`
}

type choiceStateManifest struct {
	Kind          uint32 `json:"kind"`
	ResponseBytes uint32 `json:"response_bytes"`
	PayloadSHA256 string `json:"payload_sha256"`
	Fields        []struct {
		ID          uint32 `json:"id"`
		Name        string `json:"name"`
		BackupKey   uint32 `json:"backup_key"`
		BackupWidth int    `json:"backup_width"`
	} `json:"fields"`
	Guards         []json.RawMessage `json:"guards"`
	EnumConversion struct {
		BackupByModel []uint32 `json:"backup_by_model"`
	} `json:"enum_conversion"`
}

type closeSettingManifest struct {
	Kind          uint32 `json:"kind"`
	PayloadSHA256 string `json:"payload_sha256"`
}

type CloseObserver struct {
	Diagnostics    *Diagnostics `json:"-"`
	policy         SettingPolicy
	closeStateELF  []byte
	closeStateMan  closeStateManifest
	choiceStateELF []byte
	choiceStateMan choiceStateManifest
	closeSetELF    []byte
	closeSetMan    closeSettingManifest
}

func LoadCloseObserver(store *assets.Store) (*CloseObserver, error) {
	o := &CloseObserver{}
	raw, err := store.Read("legacy/native/close-state.json")
	if err != nil {
		return nil, err
	}
	if err := json.Unmarshal(raw, &o.closeStateMan); err != nil {
		return nil, err
	}
	o.closeStateELF, err = store.Read("legacy/native/close-state.elf")
	if err != nil {
		return nil, err
	}
	if sha256Hex(o.closeStateELF) != o.closeStateMan.PayloadSHA256 {
		return nil, errors.New("close-state.elf SHA-256 mismatch")
	}

	raw, err = store.Read("legacy/native/choice-state.json")
	if err != nil {
		return nil, err
	}
	if err := json.Unmarshal(raw, &o.choiceStateMan); err != nil {
		return nil, err
	}
	o.choiceStateELF, err = store.Read("legacy/native/choice-state.elf")
	if err != nil {
		return nil, err
	}
	if sha256Hex(o.choiceStateELF) != o.choiceStateMan.PayloadSHA256 {
		return nil, errors.New("choice-state.elf SHA-256 mismatch")
	}

	raw, err = store.Read("legacy/native/close-setting.json")
	if err != nil {
		return nil, err
	}
	if err := json.Unmarshal(raw, &o.closeSetMan); err != nil {
		return nil, err
	}
	o.closeSetELF, err = store.Read("legacy/native/close-setting.elf")
	if err != nil {
		return nil, err
	}
	if sha256Hex(o.closeSetELF) != o.closeSetMan.PayloadSHA256 {
		return nil, errors.New("close-setting.elf SHA-256 mismatch")
	}
	return o, nil
}

type CloseCheckRow struct {
	ID          string `json:"id"`
	Name        string `json:"name"`
	Status      string `json:"status"` // safe | needs-reset | blocked | unknown
	Current     string `json:"current,omitempty"`
	Saved       string `json:"saved,omitempty"`
	Target      string `json:"target"`
	TargetLabel string `json:"target_label"`
	Automatic   bool   `json:"automatic"`
	ReasonCode  string `json:"reason_code,omitempty"`
	Reason      string `json:"reason,omitempty"`
}

type CloseCheckReport struct {
	CameraIdle bool            `json:"camera_idle"`
	Ready      bool            `json:"ready"`
	NeedsReset []string        `json:"needs_reset"`
	Blocked    []string        `json:"blocked"`
	Rows       []CloseCheckRow `json:"rows"`
}

func buildA67PRequest(nonce []byte, kind uint32, param uint64, respSize uint32) []byte {
	req := make([]byte, 40) // <4sI16sIQI
	copy(req[0:4], "A67P")
	binary.LittleEndian.PutUint32(req[4:8], 1)
	copy(req[8:24], nonce)
	binary.LittleEndian.PutUint32(req[24:28], kind)
	binary.LittleEndian.PutUint64(req[28:36], param)
	binary.LittleEndian.PutUint32(req[36:40], respSize)
	return req
}

func (o *CloseObserver) Observe(sess usb.CameraSession, features []string) (*CloseCheckReport, error) {
	needSet := make(map[string]bool)
	var origFeatures []string
	needChoices := false
	for _, f := range features {
		if _, ok := CloseRules[f]; !ok {
			continue
		}
		if needSet[f] {
			continue
		}
		needSet[f] = true
		if _, ok := settingsMeta[f]; ok {
			origFeatures = append(origFeatures, f)
		}
		if f == "ftp" || f == "exposure" || f == "native_english" || f == "cine_ei" {
			needChoices = true
		}
	}
	if len(needSet) == 0 {
		return &CloseCheckReport{CameraIdle: true, Ready: true}, nil
	}

	nonce := randomNonce16()
	cameraIdle := true
	type obsFeat struct {
		pair               *SettingPair
		current            string
		saved              string
		verified           bool
		recallInactive     bool
		hasRecall          bool
		customKeysReleased *bool
		transferIdle       *bool
		connectionIdle     *bool
		mediaReleased      *bool
	}
	obsMap := make(map[string]*obsFeat)
	for f := range needSet {
		obsMap[f] = &obsFeat{}
	}

	if len(origFeatures) > 0 {
		req := buildA67PRequest(nonce, o.closeStateMan.Kind, 0, o.closeStateMan.ResponseBytes)
		raw, err := sess.Invoke(o.closeStateELF, req)
		if err != nil {
			return nil, err
		}
		runtimeRows, runtimeMeta, err := o.parseCloseStateReply(raw, nonce)
		if err != nil {
			return nil, err
		}
		if runtimeRows[0x17] != 0 || runtimeRows[0x18] != 0 {
			cameraIdle = false
		}
		var matched []*SettingPair
		for _, pair := range runtimeMeta.pairs {
			if pair == nil {
				continue
			}
			if !needSet[pair.Feature] && pair.Shadow != pair.Current && !pair.Unrelated {
				return nil, fmt.Errorf("非迁移字段 %s 双槽不一致", pair.Feature)
			}
			if needSet[pair.Feature] {
				matched = append(matched, pair)
			}
		}
		for _, f := range origFeatures {
			meta := settingsMeta[f]
			a, err := sess.ReadBackup(meta.backupKey)
			o.Diagnostics.setting(meta.fieldName, "saved_first", meta.backupKey, a, err)
			if err != nil || len(a) != 1 || int(a[0]) >= len(meta.values) {
				return nil, fmt.Errorf("保存状态读取失败：%s", f)
			}
			b, err := sess.ReadBackup(meta.backupKey)
			o.Diagnostics.setting(meta.fieldName, "saved_second", meta.backupKey, b, err)
			if err != nil || len(b) != 1 || b[0] != a[0] {
				return nil, fmt.Errorf("保存状态读取不稳定：%s", f)
			}
			curVal, ok := runtimeRows[meta.paramID]
			if !ok || int(curVal) >= len(meta.values) {
				return nil, fmt.Errorf("运行状态枚举无效：%s", f)
			}
			entry := obsMap[f]
			entry.current = meta.values[curVal]
			entry.saved = meta.values[a[0]]
			entry.verified = true
			if f == "exposure" || f == "cine_ei" {
				entry.hasRecall = true
				entry.recallInactive = runtimeRows[0x66] == 0 && runtimeRows[0x376] == 0 &&
					runtimeRows[0x377] == 0 && runtimeRows[0x1171] == 0
			}
			if f == "ftp" {
				q := runtimeMeta.quiescent
				mr := runtimeMeta.quiescent && runtimeMeta.resourcesIdle
				entry.transferIdle = &q
				entry.connectionIdle = &q
				entry.mediaReleased = &mr
			}
		}
		// Re-read the whole model with an independent request after every Backup sample.
		if len(matched) > 0 {
			fresh := randomNonce16()
			verify, err := sess.Invoke(o.closeStateELF, buildA67PRequest(fresh, o.closeStateMan.Kind, 0, o.closeStateMan.ResponseBytes))
			if err != nil {
				return nil, err
			}
			rows, meta2, err := o.parseCloseStateReply(verify, fresh)
			if err != nil {
				return nil, err
			}
			if meta2 != runtimeMeta || !maps.Equal(rows, runtimeRows) {
				return nil, errors.New("检查期间机身状态发生变化，请待相机空闲后重新检测。")
			}
			for _, pair := range matched {
				obsMap[pair.Feature].pair = pair
			}
		}
	}

	if needChoices {
		req := buildA67PRequest(nonce, o.choiceStateMan.Kind, 0, o.choiceStateMan.ResponseBytes)
		raw1, err := sess.Invoke(o.choiceStateELF, req)
		if err != nil {
			return nil, err
		}
		idle1, vals1, err := o.parseChoiceReply(raw1, nonce)
		if err != nil {
			return nil, err
		}
		if !idle1 {
			cameraIdle = false
		}
		modelByBackup := make(map[uint32]uint32, len(o.choiceStateMan.EnumConversion.BackupByModel))
		for idx, bk := range o.choiceStateMan.EnumConversion.BackupByModel {
			modelByBackup[bk] = uint32(idx)
		}
		savedChoices := make(map[uint32]uint32)
		for _, fld := range o.choiceStateMan.Fields {
			include := (needSet["native_english"] && fld.ID == 0x5ea) ||
				(needSet["ftp"] && fld.ID > 0x5ea) ||
				((needSet["exposure"] || needSet["cine_ei"]) && exposureKeyIDs[fld.ID])
			if !include {
				continue
			}
			r1, err := sess.ReadBackup(fld.BackupKey)
			o.Diagnostics.setting(fld.Name, "saved_first", fld.BackupKey, r1, err)
			if err != nil || len(r1) != fld.BackupWidth {
				return nil, fmt.Errorf("自定义键/语言保存值读取失败 (0x%x)", fld.ID)
			}
			r2, err := sess.ReadBackup(fld.BackupKey)
			o.Diagnostics.setting(fld.Name, "saved_second", fld.BackupKey, r2, err)
			if err != nil || !bytes.Equal(r1, r2) {
				return nil, fmt.Errorf("自定义键/语言保存值读取期间发生变化 (0x%x)", fld.ID)
			}
			val := decodeLittleUint(r1)
			if fld.ID > 0x5ea {
				mapped, ok := modelByBackup[val]
				if !ok {
					return nil, fmt.Errorf("自定义键保存值不在原厂枚举表中 (0x%x=%d)", fld.ID, val)
				}
				val = mapped
			}
			o.Diagnostics.Add(Check{Scope: "setting", Kind: "choice", State: "compared", Field: fld.Name, Values: map[string]int64{"id": int64(fld.ID), "current": int64(vals1[fld.ID]), "saved": int64(val)}})
			if val != vals1[fld.ID] {
				return nil, fmt.Errorf("自定义键/语言运行值与保存值不一致，请等待机身保存完成后重新检查")
			}
			savedChoices[fld.ID] = val
		}
		raw2, err := sess.Invoke(o.choiceStateELF, req)
		if err != nil {
			return nil, err
		}
		idle2, vals2, err := o.parseChoiceReply(raw2, nonce)
		if err != nil {
			return nil, err
		}
		if idle2 != idle1 || !mapsEqual(vals1, vals2) {
			for _, fld := range o.choiceStateMan.Fields {
				if vals1[fld.ID] != vals2[fld.ID] {
					o.Diagnostics.Add(Check{Scope: "setting", Kind: "choice", State: "unstable", Field: fld.Name, Values: map[string]int64{"id": int64(fld.ID), "first": int64(vals1[fld.ID]), "second": int64(vals2[fld.ID])}})
				}
			}
			return nil, errors.New("检查期间相机设置发生变化，请重新检查")
		}
		if needSet["native_english"] {
			v := savedChoices[0x5ea]
			label := "other"
			if v == 25 {
				label = "chinese"
			} else if v == 0 {
				label = "english"
			}
			obsMap["native_english"].current = label
			obsMap["native_english"].saved = label
			obsMap["native_english"].verified = true
		}
		if needSet["ftp"] {
			released := true
			for id, v := range savedChoices {
				if id > 0x5ea && slices.Contains(o.policy.BlockedKeys["ftp"], v) {
					released = false
					break
				}
			}
			obsMap["ftp"].customKeysReleased = &released
		}
		if needSet["exposure"] {
			released := true
			for id := range exposureKeyIDs {
				v := savedChoices[id]
				if slices.Contains(o.policy.BlockedKeys["exposure"], v) {
					released = false
					break
				}
			}
			obsMap["exposure"].customKeysReleased = &released
		}
		if needSet["cine_ei"] {
			released := true
			for id := range exposureKeyIDs {
				if slices.Contains(o.policy.BlockedKeys["cine_ei"], savedChoices[id]) {
					released = false
					break
				}
			}
			obsMap["cine_ei"].customKeysReleased = &released
		}
	}

	report := &CloseCheckReport{CameraIdle: cameraIdle, Ready: true}
	for _, id := range []string{"ftp", "sound", "shutter", "exposure", "native_english", "cine_ei"} {
		if !needSet[id] {
			continue
		}
		rule := CloseRules[id]
		st := obsMap[id]
		row := CloseCheckRow{
			ID: id, Name: rule.Name, Current: st.current, Saved: st.saved,
			Target: rule.Target, TargetLabel: rule.TargetLabel, Automatic: rule.AutoCapable,
		}
		switch {
		case !st.verified || !cameraIdle:
			row.Status = "unknown"
			row.ReasonCode = "camera_not_idle"
			if !st.verified {
				row.ReasonCode = "unverified"
			}
			row.Reason = "无法可靠确认机身空闲或设置状态。" + rule.Instruction
		case st.hasRecall && !st.recallInactive:
			row.Status = "blocked"
			row.ReasonCode = "recall_active"
			row.Reason = "请先退出存储调用（MR），再重新检查。"
		case st.customKeysReleased != nil && !*st.customKeysReleased:
			row.Status = "blocked"
			row.ReasonCode = id + "_keys_bound"
			row.Reason = "仍有自定义键绑定该功能，请先在相机自定义键设置中解除绑定，再重新检查。"
		case st.pair != nil:
			row.Automatic = false
			if !containsStr(st.pair.Saved, st.saved) {
				row.Status, row.ReasonCode, row.Reason = "blocked", "saved_mismatch", "保存值未通过兼容检查，已保留原设置。"
				if id == "sound" {
					row.ReasonCode = "silent_audio_extended"
				}
			} else if id == "ftp" && (st.mediaReleased == nil || !*st.mediaReleased) {
				row.Status, row.ReasonCode, row.Reason = "blocked", "ftp_busy", rule.Instruction
			} else {
				row.Status, row.Target, row.TargetLabel = "safe", st.saved, "保持原设置"
				row.ReasonCode, row.Reason = "preserve_setting", "保留原有设置。"
				if id == "sound" {
					row.ReasonCode, row.Reason = "preserve_silent_audio", "保留静音模式和原有音频信号设置。"
				}
			}
		case st.current != st.saved:
			row.Status = "blocked"
			row.ReasonCode = "saved_mismatch"
			row.Reason = "运行值与保存值不一致，请等待相机保存完成后重新检查。"
		default:
			stopped := true
			if id == "ftp" {
				if st.transferIdle == nil || st.connectionIdle == nil || st.mediaReleased == nil {
					row.Status = "unknown"
					row.ReasonCode = "ftp_release_unknown"
					row.Reason = "FTP 传输与介质释放状态未知。"
					stopped = false
				} else {
					stopped = *st.transferIdle && *st.connectionIdle && *st.mediaReleased
				}
			}
			if row.Status == "" {
				if containsStr(o.policy.Allowed[id], st.current) && stopped {
					row.Status = "safe"
				} else if rule.AutoCapable && containsStr(o.policy.Reset[id], st.current) {
					row.Status = "needs-reset"
					row.ReasonCode = "active_setting"
					row.Reason = fmt.Sprintf("当前为 %s，迁移时将自动复位为「%s」。", st.current, rule.TargetLabel)
				} else {
					row.Status = "blocked"
					row.Automatic = false
					row.ReasonCode = "manual_reset_required"
					row.Reason = rule.Instruction
				}
			}
		}
		if row.Status == "needs-reset" {
			report.NeedsReset = append(report.NeedsReset, id)
		} else if row.Status != "safe" {
			report.Blocked = append(report.Blocked, id)
			report.Ready = false
		}
		o.Diagnostics.Add(Check{Scope: "setting", Kind: "decision", State: row.Status, Field: row.Target, Feature: id, Rule: row.ReasonCode})
		report.Rows = append(report.Rows, row)
	}
	return report, nil
}

// AutoResetSetting runs the verified close-setting.elf resetter for one supported feature.
func (o *CloseObserver) AutoResetSetting(sess usb.CameraSession, feature, currentVal string) error {
	meta, ok := settingsMeta[feature]
	if !ok {
		return fmt.Errorf("功能 %s 不支持自动复位", feature)
	}
	orderIdx := -1
	for i, name := range settingOrder {
		if name == feature {
			orderIdx = i
			break
		}
	}
	oldIdx := -1
	for i, v := range meta.values {
		if v == currentVal {
			oldIdx = i
			break
		}
	}
	if orderIdx < 0 || oldIdx < 0 || !containsStr(o.policy.Reset[feature], currentVal) {
		return fmt.Errorf("无效自动复位状态：%s=%s", feature, currentVal)
	}
	nonce := randomNonce16()
	req := make([]byte, 40) // <4sI16sIIII
	copy(req[0:4], "A67P")
	binary.LittleEndian.PutUint32(req[4:8], 1)
	copy(req[8:24], nonce)
	binary.LittleEndian.PutUint32(req[24:28], o.closeSetMan.Kind)
	binary.LittleEndian.PutUint32(req[28:32], uint32(orderIdx+1))
	binary.LittleEndian.PutUint32(req[32:36], uint32(oldIdx))
	binary.LittleEndian.PutUint32(req[36:40], 1024)

	raw, err := sess.Invoke(o.closeSetELF, req)
	if err != nil {
		return err
	}
	if len(raw) != 1068 {
		return fmt.Errorf("自动复位回复长度异常 (%d)", len(raw))
	}
	if string(raw[0:4]) != "A67B" || binary.LittleEndian.Uint32(raw[4:8]) != 1 || !bytes.Equal(raw[8:24], nonce) {
		return errors.New("自动复位回复标识不匹配")
	}
	status := binary.LittleEndian.Uint32(raw[24:28])
	if status != 0 {
		o.Diagnostics.Add(Check{Scope: "setting", Kind: "reset", State: "native_status", Field: meta.fieldName, Values: map[string]int64{"status": int64(status), "old": int64(oldIdx)}})
		return fmt.Errorf("自动复位被原生守卫拒绝（status=%d）", status)
	}
	if binary.LittleEndian.Uint64(raw[44+20*8:44+21*8]) != 1 || binary.LittleEndian.Uint64(raw[44+21*8:44+22*8]) != 1 {
		return errors.New("原生设置调用未确认返回")
	}
	return nil
}

type closeRuntimeMeta struct {
	pairs         [32]*SettingPair
	quiescent     bool
	resourcesIdle bool
}

func (o *CloseObserver) parseCloseStateReply(raw, nonce []byte) (map[uint32]uint32, closeRuntimeMeta, error) {
	if len(raw) != 1068 || len(o.closeStateMan.Fields) > 32 {
		return nil, closeRuntimeMeta{}, fmt.Errorf("关闭状态回复长度不符 (%d)", len(raw))
	}
	if string(raw[0:4]) != "A67B" || binary.LittleEndian.Uint32(raw[4:8]) != 1 || !bytes.Equal(raw[8:24], nonce) {
		return nil, closeRuntimeMeta{}, errors.New("关闭状态回复身份不匹配")
	}
	status := binary.LittleEndian.Uint32(raw[24:28])
	if status != 0 {
		o.Diagnostics.Add(Check{Scope: "setting", Kind: "runtime", State: "native_status", Values: map[string]int64{"status": int64(status)}})
		return nil, closeRuntimeMeta{}, fmt.Errorf("关闭状态读取未通过（status=%d）", status)
	}
	var w [32]uint64
	for i := 0; i < 32; i++ {
		w[i] = binary.LittleEndian.Uint64(raw[44+i*8 : 44+(i+1)*8])
	}
	if w[0] != 1 || w[4] != 2 || int(w[5]) != len(o.closeStateMan.Fields) || int(w[6]) != len(o.closeStateMan.Guards) || w[7] != 0 || w[13] > 2 {
		return nil, closeRuntimeMeta{}, errors.New("关闭状态双读或代码身份验证未通过")
	}
	var firstErr error
	var pairs [32]*SettingPair
	vals := make(map[uint32]uint32, len(o.closeStateMan.Fields))
	byName := make(map[string]uint32, len(o.closeStateMan.Fields))
	for i, fld := range o.closeStateMan.Fields {
		row := raw[300+i*16 : 316+i*16]
		id := binary.LittleEndian.Uint32(row[0:4])
		width := binary.LittleEndian.Uint32(row[4:8])
		if id != fld.ID || width != fld.Width || (width != 1 && width != 4) {
			o.Diagnostics.Add(Check{Scope: "setting", Kind: "layout", State: "mismatch", Field: fld.Name, Values: map[string]int64{"id": int64(fld.ID), "width": int64(fld.Width), "returned_id": int64(id), "returned_width": int64(width)}})
			if firstErr == nil {
				firstErr = fmt.Errorf("关闭状态字段不匹配: %s", fld.Name)
			}
			continue
		}
		cur := decodeLittleUint(row[8 : 8+width])
		shd := decodeLittleUint(row[8+width : 8+2*width])
		pairs[i] = o.pair(id, cur, shd)
		state := "equal"
		if cur != shd {
			switch {
			case pairs[i] != nil:
				state = "known_pair"
			case containsStr(o.policy.Derived, fld.Name):
				state = "derived"
			default:
				state = "mismatch"
				if firstErr == nil {
					firstErr = fmt.Errorf("字段 %s 双槽不一致 (%d != %d)", fld.Name, cur, shd)
				}
			}
		}
		if o.Diagnostics != nil {
			o.Diagnostics.Add(Check{Scope: "setting", Kind: "runtime", State: state, Field: fld.Name, Values: map[string]int64{"id": int64(id), "current": int64(cur), "shadow": int64(shd)}})
		}
		vals[id] = cur
		byName[fld.Name] = cur
	}
	if firstErr != nil {
		return nil, closeRuntimeMeta{}, firstErr
	}
	pendingZero := true
	for name, v := range byName {
		if strings.HasPrefix(name, "is_") && v != 0 {
			pendingZero = false
		}
	}
	quiescent := pendingZero &&
		byName["ftp_transfer_canceling"] == 1 &&
		byName["ftp_stopping"] == 1 &&
		byName["ftp_function_internal_state"] == 0 &&
		byName["ftp_transfer_state"] == 10

	resIdle := (w[15] == 0 || w[15] == 1) && w[16] == w[17] && w[18] == w[19]
	if w[12] != 0 && !(w[16] != 0 && w[18] != 0) {
		resIdle = false
	}
	for i := uint64(0); i < w[13]; i++ {
		off := 812 + int(i)*32
		chState := binary.LittleEndian.Uint32(raw[off+4 : off+8])
		chThread := binary.LittleEndian.Uint64(raw[off+8 : off+16])
		if chState != 0 || chThread != 0 {
			resIdle = false
		}
	}
	return vals, closeRuntimeMeta{pairs: pairs, quiescent: quiescent, resourcesIdle: resIdle}, nil
}

func (o *CloseObserver) parseChoiceReply(raw, nonce []byte) (bool, map[uint32]uint32, error) {
	if len(raw) != 44+int(o.choiceStateMan.ResponseBytes) {
		return false, nil, fmt.Errorf("选择状态回复长度不符 (%d)", len(raw))
	}
	if string(raw[0:4]) != "A67B" || binary.LittleEndian.Uint32(raw[4:8]) != 1 || !bytes.Equal(raw[8:24], nonce) {
		return false, nil, errors.New("选择状态回复身份不匹配")
	}
	if status := binary.LittleEndian.Uint32(raw[24:28]); status != 0 {
		o.Diagnostics.Add(Check{Scope: "setting", Kind: "choice", State: "native_status", Values: map[string]int64{"status": int64(status)}})
		return false, nil, fmt.Errorf("选择状态原生读取未通过（status=%d）", status)
	}
	var w [32]uint64
	for i := 0; i < 32; i++ {
		w[i] = binary.LittleEndian.Uint64(raw[44+i*8 : 44+(i+1)*8])
	}
	if w[0] != 1 || w[4] != 2 || int(w[5]) != len(o.choiceStateMan.Fields) || int(w[6]) != len(o.choiceStateMan.Guards) || w[7] != 0 {
		return false, nil, errors.New("选择状态双读或代码身份未确认")
	}
	vals := make(map[uint32]uint32, len(o.choiceStateMan.Fields))
	for i, fld := range o.choiceStateMan.Fields {
		off := 300 + i*16
		id := binary.LittleEndian.Uint32(raw[off : off+4])
		width := binary.LittleEndian.Uint32(raw[off+4 : off+8])
		cur := binary.LittleEndian.Uint32(raw[off+8 : off+12])
		if id != fld.ID || width != 4 {
			return false, nil, fmt.Errorf("选择状态字段不符: %s", fld.Name)
		}
		vals[id] = cur
	}
	if vals[0x17] >= 16 || vals[0x18] >= 16 || vals[0x5ea] >= 34 {
		return false, nil, errors.New("选择状态枚举越界")
	}
	return vals[0x17] == 0 && vals[0x18] == 0, vals, nil
}

func decodeLittleUint(b []byte) uint32 {
	var v uint32
	for i := 0; i < len(b) && i < 4; i++ {
		v |= uint32(b[i]) << (8 * i)
	}
	return v
}

func mapsEqual(a, b map[uint32]uint32) bool {
	if len(a) != len(b) {
		return false
	}
	for k, v := range a {
		if b[k] != v {
			return false
		}
	}
	return true
}

func containsStr(list []string, target string) bool {
	for _, s := range list {
		if s == target {
			return true
		}
	}
	return false
}

// Helper for hex debugging if needed.
func hexPrefix(b []byte, n int) string {
	if len(b) > n {
		b = b[:n]
	}
	return hex.EncodeToString(b)
}
