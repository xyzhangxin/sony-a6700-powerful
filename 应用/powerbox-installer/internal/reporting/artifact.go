package reporting

import (
	"archive/zip"
	"bytes"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"strings"
)

// The Cloud v1 event list is bounded. Keep the complete comparisons in
// the private report.json attachment, using the same request and receipt
// for retries. No file paths, filesystem traversal or raw logs are involved.
func (t *Trace) report(operation, sha string) []byte {
	d := &t.Details.Diagnostics
	if len(d.Checks)+len(d.Transactions) == 0 {
		return nil
	}
	raw, _ := json.Marshal(object{"schema": "powerbox.pba.checks/v1", "operation_id": operation, "package_set_sha256": sha, "checks": d.Checks, "transactions": d.Transactions})
	return raw
}

func archiveReport(data []byte) ([]byte, error) {
	var buf bytes.Buffer
	w := zip.NewWriter(&buf)
	f, err := w.Create("report.json")
	if err != nil {
		return nil, err
	}
	if _, err = f.Write(data); err != nil {
		return nil, err
	}
	if err = w.Close(); err != nil {
		return nil, err
	}
	if buf.Len() > 5*1024*1024 {
		return nil, errors.New("诊断附件超过服务大小限制")
	}
	return buf.Bytes(), nil
}
func (c *Client) sendReport(e envelope, details []byte) (int, error) {
	if len(details) == 0 {
		return c.post("feedback", e)
	}
	data, err := archiveReport(details)
	if err != nil {
		return 0, err
	}
	if wait, err := c.post("feedback", e); err != nil {
		return wait, err
	}
	e.Body = data
	wait, err := c.post("feedback/"+e.ID+"/artifact", e)
	if err != nil {
		return wait, fmt.Errorf("反馈 %s 的摘要已收到，差异明细未确认，请重试。%w", e.ID, err)
	}
	return 0, nil
}
func artifactRoute(route string) bool {
	return strings.HasPrefix(route, "feedback/") && strings.HasSuffix(route, "/artifact")
}
func artifactHash(data []byte) string { return fmt.Sprintf("%x", sha256.Sum256(data)) }
