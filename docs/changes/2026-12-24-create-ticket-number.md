# autotask_create_ticket returns the ticket number

- After a successful create the tool reads the ticket once by id and adds `ticketNumber` to the result.
  Autotask's create answer holds only the id.
- The create itself is unchanged and is still sent once. The read-back has its own cap of 8 seconds,
  retries included. If it fails or times out, the result is still a success: `ticketNumber` is null and
  `warning` says that the ticket was created and must not be created again.
- When Autotask returns no id, nothing is read back and the existing "outcome is unknown" warning stands.
- Parameters and the other result fields are unchanged. `autotask_assign_least_loaded_resource` is unchanged.
