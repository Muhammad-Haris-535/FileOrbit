# A preview/processing subprocess imports this entry point as __mp_main__.
# Leave the Tk/tray app unloaded in those workers.
if __name__ == '__main__':
    from fileorbit.app import main
    main()
