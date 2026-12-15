import os, sys, traceback
os.chdir(os.path.dirname(os.path.abspath(__file__)))

try:
    from gui import main
    main()
except Exception:
    msg = traceback.format_exc()
    try:
        with open('error.log', 'w', encoding='utf-8') as f:
            f.write(msg)
    except Exception:
        pass
    try:
        import tkinter, tkinter.messagebox as mb
        r = tkinter.Tk(); r.withdraw()
        mb.showerror('windroida dns', msg[-1500:])
    except Exception:
        pass
    sys.exit(1)
