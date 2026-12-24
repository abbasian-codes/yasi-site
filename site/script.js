function toggleMenu() {
  const menu = document.getElementById("mobileMenu")
  const open = document.getElementById("menuOpen")
  const close = document.getElementById("menuClose")

  menu.classList.toggle("active")

  if (menu.classList.contains("active")) {
    open.style.display = "none"
    close.style.display = "block"
  } else {
    open.style.display = "block"
    close.style.display = "none"
  }
}
