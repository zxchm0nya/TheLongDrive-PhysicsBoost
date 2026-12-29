extends "res://addons/alapok_net/enet_backend.gd"
func host(_max_players: int) -> MultiplayerPeer:
	var peer := ENetMultiplayerPeer.new()
	peer.set_bind_ip("127.0.0.1")
	if peer.create_server(39846,1) != OK: return null
	return peer
func session_started(_net:Node, _hosting:bool) -> void:
	pass
func process(_net:Node,_delta:float) -> void:
	pass
