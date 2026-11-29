#include <stdio.h>
#include <unistd.h>
#include <sys/wait.h>
#include <sys/mount.h>
#include <sys/reboot.h>
int main(){mount("proc","/proc","proc",0,0);chdir("/work");int s;if(!fork()){execl("/usr/bin/python3","/usr/bin/python3","-u","probe.py",NULL);_exit(127);}wait(&s);printf("GUEST_STATUS %d\n",s);fflush(stdout);sync();reboot(RB_POWER_OFF);return 1;}
