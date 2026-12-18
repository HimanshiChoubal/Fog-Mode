# Firecracker (not implemented)

The idea was to run the agent's tools inside a Firecracker micro-VM. The agent now has no tools: it fills a form and phrases a warning, and all other work happens in Spring Boot behind Cedar checks. So there is nothing to isolate yet.

Firecracker needs Linux with KVM, which the Windows on ARM64 development machine cannot provide.

If the agent later gets tools that run code or touch files, the plan would be: one micro-VM per request with no network except the internal API, a read-only root file system, and a short time limit.