"""Windows QA only: verify the GUI host can start Python and brand spawned workers."""
import io
import multiprocessing as mp
import sys
from pathlib import Path
import traceback


def verify_child(connection):
    with connection:
        connection.send(sys.executable)


def verify():
    from PIL import Image
    import tkinter
    import pypdfium2 as pdfium
    from pypdf import PdfWriter

    name = "FileOrbitRuntime.exe"
    assert Path(sys.executable).name == Path(sys._base_executable).name == name
    assert Image.new("RGB", (2, 2)).size == (2, 2)
    pdf=io.BytesIO()
    writer=PdfWriter()
    writer.add_blank_page(width=100,height=100)
    writer.write(pdf)
    with pdfium.PdfDocument(pdf.getvalue()) as doc:
        assert len(doc) == 1
    version = tkinter.Tcl().eval("info patchlevel")
    context = mp.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    child = context.Process(target=verify_child, args=(sender,))
    child.start()
    sender.close()
    try:
        with receiver:
            assert receiver.poll(15), "The spawned process did not respond"
            assert Path(receiver.recv()).name == name
    finally:
        child.join(3)
        if child.is_alive():
            child.terminate()
            child.join(2)
    assert child.exitcode == 0
    return f"PASS: Branded GUI host loaded pinned Python, Pillow, PDFium, and Tcl {version}, and started a branded multiprocessing worker."


if __name__ == "__main__":
    report = Path(sys.argv[1])
    try:
        report.write_text(verify() + "\n", encoding="utf-8")
    except BaseException:
        report.write_text(traceback.format_exc(), encoding="utf-8")
        raise
