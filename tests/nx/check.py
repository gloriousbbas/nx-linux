"""Check of an installed NX, runs inside it: nx-linux try.

Makes a part, a drawing, a PDF, a STEP and a Parasolid file in the folder of the first argument and writes the results to result.txt.
"""
import math
import os
import sys
import time
import traceback

import NXOpen
import NXOpen.Drawings
import NXOpen.Features

out = sys.argv[1]
log = open(os.path.join(out, "result.txt"), "w", encoding="utf-8")
s = NXOpen.Session.GetSession()


def step(name, f):
    t = time.time()
    try:
        r = f()
        log.write(f"ok   {name}: {time.time()-t:.1f} s {r or ''}\n")
    except Exception as e:
        log.write(f"FAIL {name}: {e!r}\n{traceback.format_exc()}\n")
    log.flush()


def need(condition, text):
    if not condition:
        raise ValueError(text)


def path(n):
    p = os.path.join(out, n)
    if os.path.exists(p):
        os.remove(p)
    return p


def written(name, least):
    size = os.path.getsize(os.path.join(out, name))
    need(size >= least, f"{name} is too small: {size} bytes")
    return size


def new():
    s.Parts.NewDisplay(path("check.prt"), NXOpen.Part.Units.Millimeters)


def model():
    p = s.Parts.Work
    b = p.Features.CreateBlockFeatureBuilder(NXOpen.Features.Feature.Null)
    b.SetOriginAndLengths(NXOpen.Point3d(0.0, 0.0, 0.0), "100", "60", "20")
    f = b.CommitFeature()
    b.Destroy()
    body = f.GetBodies()[0]
    e = p.Features.CreateEdgeBlendBuilder(NXOpen.Features.Feature.Null)
    c = p.ScCollectors.CreateCollector()
    edges = [x for x in body.GetEdges() if abs(x.GetLength() - 100) < 1e-6]
    c.ReplaceRules([p.ScRuleFactory.CreateRuleEdgeDumb(edges)], False)
    e.AddChainset(c, "5")
    e.CommitFeature()
    e.Destroy()
    m = p.MeasureManager.NewMassProperties([p.UnitCollection.FindObject(u) for u in ("SquareMilliMeter", "CubicMilliMeter", "Kilogram", "MilliMeter", "Newton")], 0.99, [body])
    expected = 100 * 60 * 20 - 4 * 100 * 25 * (1 - math.pi / 4)  # four edges of 100 mm, blend 5 mm
    need(len(edges) == 4 and abs(m.Volume - expected) < 0.1, f"volume {m.Volume} instead of {expected}")
    return f"volume {m.Volume:.2f}"


def save():
    s.Parts.Work.Save(NXOpen.BasePart.SaveComponents.TrueValue, NXOpen.BasePart.CloseAfterSave.FalseValue)
    return written("check.prt", 10_000)


def stepfile():
    c = s.DexManager.CreateStepCreator()
    c.ExportAs = NXOpen.StepCreator.ExportAsOption.Ap242
    c.ExportFrom = NXOpen.StepCreator.ExportFromOption.ExistingPart
    c.InputFile = os.path.join(out, "check.prt")
    c.OutputFile = path("check.stp")
    c.ObjectTypes.Solids = True
    c.LayerMask = "1-256"
    c.FileSaveFlag = False
    c.ProcessHoldFlag = True
    c.Commit()
    c.Destroy()
    faces = open(os.path.join(out, "check.stp")).read().count("ADVANCED_FACE")
    need(faces == 10, f"{faces} faces in the STEP file instead of 10")
    return f"faces {faces}"


def parasolid():
    c = s.DexManager.CreateParasolidExporter()
    c.ObjectTypes.Solids = True
    c.InputFile = os.path.join(out, "check.prt")
    c.ParasolidVersion = NXOpen.ParasolidExporter.ParasolidVersionOption.Current
    c.OutputFile = path("check.x_t")
    c.Commit()
    c.Destroy()
    return written("check.x_t", 2_000)


def drawing():
    p = s.Parts.Work
    b = p.DrawingSheets.DrawingSheetBuilder(NXOpen.Drawings.DrawingSheet.Null)
    b.Option = NXOpen.Drawings.DrawingSheetBuilder.SheetOption.StandardSize
    b.Units = NXOpen.Drawings.DrawingSheetBuilder.SheetUnits.Metric
    b.Height, b.Length = 297.0, 420.0
    b.StandardMetricScale = NXOpen.Drawings.DrawingSheetBuilder.SheetStandardMetricScale.S11
    b.Commit()
    b.Destroy()
    v = p.DraftingViews.CreateBaseViewBuilder(NXOpen.Drawings.BaseView.Null)
    v.SelectModelView.SelectedView = p.ModelingViews.FindObject("Top")
    v.Placement.Placement.SetValue(NXOpen.TaggedObject.Null, p.Views.WorkView, NXOpen.Point3d(200.0, 150.0, 0.0))
    v.Commit()
    v.Destroy()
    views = len(list(p.DraftingViews))
    need(views == 1, f"{views} views on the drawing instead of 1")
    return f"views {views}"


def pdf():
    p = s.Parts.Work
    b = p.PlotManager.CreatePrintPdfbuilder()
    b.Action = NXOpen.PrintPDFBuilder.ActionOption.Native
    b.Filename = path("check.pdf")
    b.SourceBuilder.SetSheets(list(p.DrawingSheets))
    b.Commit()
    b.Destroy()
    need(open(os.path.join(out, "check.pdf"), "rb").read(5) == b"%PDF-", "not a PDF file")
    return written("check.pdf", 2_000)


def reopen():
    s.Parts.CloseAll(NXOpen.BasePart.CloseModified.CloseModified, None)
    r = s.Parts.OpenBaseDisplay(os.path.join(out, "check.prt"))
    part = r[0] if isinstance(r, tuple) else r
    features, sheets = len(list(part.Features)), len(list(part.DrawingSheets))
    need(features == 2 and sheets == 1, f"{features} features and {sheets} sheets instead of 2 and 1")
    return f"features {features}"


for f in (new, model, save, stepfile, parasolid, drawing, pdf, save, reopen):
    step(f.__name__, f)
log.write("end\n")
log.close()
