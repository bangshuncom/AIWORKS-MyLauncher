//! 插件进程兜底回收：Windows 作业对象（Job Object）。
//!
//! 正常退出走 `runtime::stop_all()`；但**强制结束**（任务管理器 / `taskkill /F` /
//! 宿主崩溃 / 断电）根本不会执行 `RunEvent::Exit`，子进程就成了孤儿。
//! 把插件进程放进一个 `KILL_ON_JOB_CLOSE` 的作业对象后：宿主进程一消失，
//! 它持有的句柄由系统关闭，作业对象随之销毁，**操作系统**会把作业内进程全部杀掉。
//! 这条兜底不依赖宿主执行任何清理代码，所以对崩溃也有效。
//!
//! 降级：宿主自己可能已被别的启动器/沙箱关进不允许 breakaway 的作业对象，
//! 此时 `AssignProcessToJobObject` 会失败。这里只记日志、不打断插件启动，
//! 行为退回“只有正常退出才回收”。

/// 把刚 spawn 的子进程纳入宿主作业对象。失败静默降级。
pub fn adopt(child: &std::process::Child) {
    #[cfg(windows)]
    imp::adopt(child);
    #[cfg(not(windows))]
    let _ = child;
}

#[cfg(windows)]
mod imp {
    use std::os::windows::io::AsRawHandle;
    use std::process::Child;
    use std::sync::OnceLock;

    use windows::core::PCWSTR;
    use windows::Win32::Foundation::HANDLE;
    use windows::Win32::System::JobObjects::{
        AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation,
        SetInformationJobObject, JOBOBJECT_EXTENDED_LIMIT_INFORMATION,
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    };

    /// 作业对象句柄（存裸值绕开 HANDLE 不是 Send/Sync 的限制；0 = 创建失败，不再重试）。
    ///
    /// 故意不 CloseHandle：句柄要一直活到宿主进程结束，由系统回收的那一刻
    /// 正是 `KILL_ON_JOB_CLOSE` 生效、杀光插件进程的时机。
    static JOB: OnceLock<isize> = OnceLock::new();

    /// 作业对象句柄（首次调用时创建）。
    pub(super) fn job() -> Option<HANDLE> {
        let raw = *JOB.get_or_init(|| unsafe {
            let created = match CreateJobObjectW(None, PCWSTR::null()) {
                Ok(h) if !h.is_invalid() => h,
                _ => return 0,
            };
            let mut info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION::default();
            info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            let set = SetInformationJobObject(
                created,
                JobObjectExtendedLimitInformation,
                &info as *const _ as *const core::ffi::c_void,
                std::mem::size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
            );
            if set.is_err() {
                // 句柄不主动关也无妨，进程退出时系统会关；这里只是放弃这次兜底
                return 0;
            }
            created.0 as isize
        });
        if raw == 0 { None } else { Some(HANDLE(raw as *mut core::ffi::c_void)) }
    }

    pub(super) fn adopt(child: &Child) {
        let Some(job_handle) = job() else { return };
        let child_handle = HANDLE(child.as_raw_handle() as *mut core::ffi::c_void);
        // 子进程句柄在进程存活期间有效；assign 之后即使宿主被强杀，OS 也会杀了它
        if let Err(e) = unsafe { AssignProcessToJobObject(job_handle, child_handle) } {
            eprintln!("[plugin-v2] 作业对象接管失败，退回仅正常退出回收: {}", e);
        }
    }
}

#[cfg(all(test, windows))]
mod tests {
    //! 只验证「子进程确实进了作业对象」这一环：
    //! KILL_ON_JOB_CLOSE 的杀进程行为由内核保证，无法在测试进程存活时复现。

    use std::os::windows::io::AsRawHandle;
    use std::process::{Command, Stdio};

    use windows::Win32::Foundation::{BOOL, HANDLE};
    use windows::Win32::System::JobObjects::IsProcessInJob;

    #[test]
    fn child_is_adopted_into_job() {
        // 用系统自带命令起一个够长的子进程，避免依赖 python
        let mut child = Command::new("cmd")
            .args(["/c", "ping -n 30 127.0.0.1"])
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
            .expect("spawn cmd");

        super::adopt(&child);

        let job = super::imp::job().expect("作业对象应创建成功");
        let mut in_job = BOOL(0);
        let queried = unsafe {
            IsProcessInJob(HANDLE(child.as_raw_handle() as *mut _), job, &mut in_job)
        };

        let _ = child.kill();
        let _ = child.wait();

        assert!(queried.is_ok(), "IsProcessInJob 调用失败");
        assert!(in_job.as_bool(), "子进程未被纳入作业对象");
    }
}
