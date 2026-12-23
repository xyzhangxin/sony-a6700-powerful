package reporting

import (
	"bytes"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"image/jpeg"
	"io"
	"net/http"
	"strings"
	"unicode/utf16"
)

// A form exists only in memory. It never joins the automatic upload queue.
type Form struct {
	ID          string   `json:"id"`
	Description string   `json:"description"`
	Images      [][]byte `json:"images"`
}

type formRetry struct {
	key                   [32]byte
	id, secret, operation string
	imageIDs              []string
	received              bool
	uploaded              int
}

func (c *Client) Feedback(f Form, coreVersion string) (string, error) {
	if !c.formMu.TryLock() {
		return "", errors.New("正在上传反馈")
	}
	defer c.formMu.Unlock()
	f.Description = strings.TrimSpace(f.Description)
	if len(utf16.Encode([]rune(f.Description))) > 1800 || len(f.Images) > 3 {
		return "", errors.New("最多填写 1800 字并附 3 张截图")
	}
	if f.ID == "" && f.Description == "" {
		return "", errors.New("请填写问题描述或附上失败日志")
	}
	for _, img := range f.Images {
		cfg, err := jpeg.DecodeConfig(bytes.NewReader(img))
		if err != nil || len(img) > 768*1024 || cfg.Width > 1920 || cfg.Height > 1920 {
			return "", errors.New("截图格式或大小无效，请重新选择")
		}
	}
	if f.ID != "" && f.Description == "" && len(f.Images) == 0 {
		return c.Upload(f.ID, false)
	}
	c.mu.Lock()
	if c.offline {
		c.mu.Unlock()
		return "", errors.New("离线模式下不能上传反馈")
	}
	var diag json.RawMessage
	var details []byte
	linked := ""
	if f.ID != "" {
		if c.sending || c.autoID != "" || c.state.Pending == nil || c.state.Pending.ID != f.ID {
			c.mu.Unlock()
			return "", errors.New("报告正在发送或已变化，请重新打开反馈")
		}
		linked = c.state.Receipt
		if linked == "" {
			var v struct {
				Diagnostic json.RawMessage `json:"diagnostic"`
			}
			if json.Unmarshal(c.state.Pending.Body, &v) != nil || len(v.Diagnostic) == 0 {
				c.mu.Unlock()
				return "", errors.New("无法读取报告")
			}
			diag = v.Diagnostic
			details = c.state.Details
		}
	}
	c.mu.Unlock()
	raw, _ := json.Marshal(f)
	key := sha256.Sum256(raw)
	if c.form == nil || c.form.key != key {
		c.form = &formRetry{key: key, id: uuid(), secret: token(), operation: uuid()}
		for range f.Images {
			c.form.imageIDs = append(c.form.imageIDs, uuid())
		}
	}
	r := c.form
	if !r.received {
		if len(diag) == 0 {
			diag, _ = json.Marshal(object{"app_version": c.version, "platform": platform(), "arch": arch(), "channel": "stable", "core_version": coreVersion, "operation_id": r.operation, "action": "diagnose", "transaction_status": "not_started", "error_code": "none", "stage_id": "pba.feedback", "packages": []object{}, "events": []object{}})
		}
		description := "PowerBox Assistant"
		if linked != "" {
			description += " · " + linked
		}
		body, _ := json.Marshal(object{"schema_version": 1, "feedback_id": r.id, "consent_version": "feedback-v1", "description": description + "\n" + f.Description, "diagnostic": diag})
		if _, err := c.sendReport(envelope{r.id, r.secret, body}, details); err != nil {
			return "", err
		}
		r.received = true
		if f.ID != "" && linked == "" {
			c.mu.Lock()
			if c.state.Pending != nil && c.state.Pending.ID == f.ID {
				c.state.Receipt = r.id
				_ = c.save()
			}
			c.mu.Unlock()
		}
	}
	for r.uploaded < len(f.Images) {
		idx := r.uploaded
		if err := c.putImage(r, r.imageIDs[idx], f.Images[idx]); err != nil {
			return "", fmt.Errorf("反馈 %s 已接收，第 %d 张截图上传失败。可原样重试", r.id, idx+1)
		}
		r.uploaded++
	}
	return r.id, nil
}

func (c *Client) putImage(r *formRetry, id string, img []byte) error {
	req, err := http.NewRequest("PUT", endpoint+"feedback/"+r.id+"/images/"+id, bytes.NewReader(img))
	if err != nil {
		return err
	}
	sha := fmt.Sprintf("%x", sha256.Sum256(img))
	req.Header.Set("X-Delete-Token", r.secret)
	req.Header.Set("X-Filename", "screenshot.jpg")
	req.Header.Set("X-Content-SHA256", sha)
	req.Header.Set("Content-Type", "image/jpeg")
	resp, err := c.http.Do(req)
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	var ack struct {
		ID     string `json:"image_id"`
		Report string `json:"feedback_id"`
		SHA    string `json:"sha256"`
		Bytes  int    `json:"bytes"`
		Status string `json:"status"`
	}
	data, err := io.ReadAll(io.LimitReader(resp.Body, 4097))
	if err != nil || len(data) > 4096 || (resp.StatusCode != 200 && resp.StatusCode != 201) || json.Unmarshal(data, &ack) != nil || ack.ID != id || ack.Report != r.id || ack.SHA != sha || ack.Bytes != len(img) || ack.Status != "received" {
		return errors.New("未确认截图接收")
	}
	return nil
}
