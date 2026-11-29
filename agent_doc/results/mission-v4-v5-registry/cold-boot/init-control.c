#include <signal.h>
#include <stdio.h>
#include <unistd.h>
#include <sys/wait.h>
#include <sys/mount.h>
#include <sys/reboot.h>

static void exit_without_sync(int sig) {
    _exit(83);
}

int main(void) {
    int status;
    if (mount("proc", "/proc", "proc", 0, 0) || chdir("/work")) return 1;
    signal(SIGUSR1, exit_without_sync);
    pid_t child = fork();
    if (child < 0) return 2;
    if (child == 0) {
        execl("/usr/bin/python3", "/usr/bin/python3", "-u", "probe.py", NULL);
        _exit(127);
    }
    if (waitpid(child, &status, 0) != child) return 3;
    printf("GUEST_STATUS %d\n", status);
    fflush(stdout);
    sync();
    reboot(RB_POWER_OFF);
    return 1;
}
