package migrator

import "github.com/sony-a6700-ftp/powerbox-installer/internal/legacy"

// Scoped to one RPC. Preflight is only used for the existing allowlisted
// summary, even when Execute returns early or Inspect returns a nil result.
type Diagnostics struct {
	legacy.Diagnostics
	Preflight *InspectResult `json:"-"`
}

// Copy the handles, sharing immutable rules and assets. No callbacks or
// diagnostics survive into another operation or a component refresh.
func (e Engine) WithDiagnostics(d *Diagnostics) *Engine {
	pb, main, fl, closeObs, ftp := *e.PB, *e.MainProf, *e.FL23, *e.CloseObs, *e.FTPMig
	ftpProfile := *ftp.Profile
	ftp.Profile = &ftpProfile
	pb.FL23 = &fl
	pb.Diagnostics, main.Diagnostics, fl.Diagnostics, closeObs.Diagnostics, ftpProfile.Diagnostics = &d.Diagnostics, &d.Diagnostics, &d.Diagnostics, &d.Diagnostics, &d.Diagnostics
	e.PB, e.MainProf, e.FL23, e.CloseObs, e.FTPMig, e.diagnostics = &pb, &main, &fl, &closeObs, &ftp, d
	return &e
}
