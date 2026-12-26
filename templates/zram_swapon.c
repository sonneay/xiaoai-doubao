/* Tiny helper: call swapon(2) on a device (BusyBox here has mkswap but no swapon). */
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <sys/swap.h>

int main(int argc, char **argv) {
    const char *dev = (argc > 1) ? argv[1] : "/dev/zram0";
    if (swapon(dev, 0) != 0) {
        fprintf(stderr, "swapon %s: %s\n", dev, strerror(errno));
        return 1;
    }
    printf("swapon %s ok\n", dev);
    return 0;
}