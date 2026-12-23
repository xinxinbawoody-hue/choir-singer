import multiprocessing

if __name__ == "__main__":
    multiprocessing.freeze_support()         # 打包以后，排五线谱的进程也从这里启动
    from choir_singer.app import main
    main()
